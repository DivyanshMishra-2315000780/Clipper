"""Confidential authorization-code client for a single configured OIDC issuer."""
import base64
from dataclasses import dataclass, field
from hashlib import sha256
import secrets
from urllib.parse import quote_plus, urlencode, urlsplit

import httpx
import jwt


@dataclass(frozen=True)
class OIDC:
    origin: str
    issuer: str
    authorization_url: str
    token_url: str
    jwks_url: str
    client_id: str
    client_secret: str = field(repr=False)
    mfa_acr: str | None = None

    def __post_init__(self):
        for url in (self.origin, self.issuer, self.authorization_url, self.token_url, self.jwks_url):
            parts = urlsplit(url)
            if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                    or parts.query or parts.fragment or "\\" in url or any(c.isspace() for c in url)):
                raise ValueError("Configure fixed HTTPS OIDC endpoints without credentials, query or fragment")
        if urlsplit(self.origin).path or not self.client_id.strip() or not self.client_secret.strip():
            raise ValueError("A bare origin, OIDC client ID and client secret are required")

    @property
    def redirect_uri(self):
        return self.origin + "/auth/callback"

    def authorization(self, state: str, verifier: str, nonce: str):
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        params = dict(client_id=self.client_id, redirect_uri=self.redirect_uri, scope="openid",
                      response_type="code", state=state, nonce=nonce, code_challenge=challenge,
                      code_challenge_method="S256")
        if self.mfa_acr:
            params["acr_values"] = self.mfa_acr
        return self.authorization_url + "?" + urlencode(params)

    def authenticate(self, client: httpx.Client, code: str, verifier: str, nonce_digest: bytes):
        # Never follow redirects or accept key locations from a returned token.
        result = client.post(
            self.token_url, auth=(quote_plus(self.client_id), quote_plus(self.client_secret)),
            data={"grant_type": "authorization_code", "code": code, "code_verifier": verifier,
                  "redirect_uri": self.redirect_uri}, follow_redirects=False,
        )
        result.raise_for_status()
        token = result.json()["id_token"]
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
            raise ValueError("Invalid signing header")
        response = client.get(self.jwks_url, follow_redirects=False)
        response.raise_for_status()
        keys = [key for key in response.json()["keys"] if key.get("kid") == header["kid"]
                and key.get("kty") == "RSA" and key.get("use", "sig") == "sig"
                and key.get("alg", "RS256") == "RS256" and "verify" in key.get("key_ops", ["verify"])]
        if len(keys) != 1:
            raise ValueError("Signing key unavailable")
        key = jwt.PyJWK.from_dict(keys[0], algorithm="RS256").key
        if key.key_size < 2048:
            raise ValueError("Unsupported signing key")
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=self.client_id,
                            issuer=self.issuer, options={"require": ["sub", "iat", "exp", "iss", "aud", "nonce"]})
        multi = isinstance(claims["aud"], list) and len(claims["aud"]) > 1
        if ("azp" in claims or multi) and claims.get("azp") != self.client_id:
            raise ValueError("Unexpected authorized party")
        if not claims["sub"] or not secrets.compare_digest(sha256(claims["nonce"].encode()).digest(), nonce_digest):
            raise ValueError("Invalid identity binding")
        amr = claims.get("amr")
        mfa = (isinstance(amr, list) and "mfa" in amr) or bool(self.mfa_acr and claims.get("acr") == self.mfa_acr)
        return claims["sub"], mfa
