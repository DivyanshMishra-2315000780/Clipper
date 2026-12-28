"""Real PostgreSQL and signed local identity fixtures. No outside connections."""
import base64
from dataclasses import replace
from hashlib import sha256
import os
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import pytest

if not os.getenv("CLIPPER_TEST_PG_BIN"):
    pytest.skip("Set CLIPPER_TEST_PG_BIN to run the OIDC tests", allow_module_level=True)

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import text

from backend.tenant.api import create_app
from backend.tenant.auth import FLOW
from backend.tenant.oidc import OIDC
from backend.tenant.sessions import COOKIE

ORIGIN = "https://app.test"
ISSUER = "https://identity.test"


class Provider:
    def __init__(self, origin):
        self.config = OIDC(origin, ISSUER, ISSUER + "/authorize", ISSUER + "/token", ISSUER + "/keys",
                           "test-app", secrets.token_urlsafe(32))
        self.subject = str(uuid4())
        self.codes = {}
        self.overrides = {}
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.exchanges = 0
        self.unavailable = False

    def authorize(self, params):
        assert params["redirect_uri"] == self.config.redirect_uri
        assert params["client_id"] == self.config.client_id and params["response_type"] == "code"
        assert params["code_challenge_method"] == "S256" and params["scope"] == "openid"
        code = secrets.token_urlsafe()
        self.codes[code] = params
        return "/auth/callback?" + urlencode({"state": params["state"], "code": code, "iss": ISSUER})

    def response(self, req):
        if str(req.url) == self.config.jwks_url:
            jwk = jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
            return httpx.Response(200, json={"keys": [dict(jwk, kid="local", use="sig", alg="RS256")]})
        assert str(req.url) == self.config.token_url
        self.exchanges += 1
        if self.unavailable:
            return httpx.Response(503)
        expected = base64.b64encode(f"test-app:{self.config.client_secret}".encode()).decode()
        assert secrets.compare_digest(req.headers["authorization"], "Basic " + expected)
        body = parse_qs(req.content.decode())
        params = self.codes.pop(body["code"][0])
        verifier = body["code_verifier"][0]
        challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
        if challenge != params["code_challenge"] or body["redirect_uri"] != [self.config.redirect_uri]:
            return httpx.Response(400)
        stamp = int(time.time())
        claims = dict(iss=ISSUER, sub=self.subject, aud=self.config.client_id, iat=stamp, exp=stamp+300,
                      nonce=params["nonce"], amr=["mfa"])
        claims.update(self.overrides)
        token = jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": "local"})
        return httpx.Response(200, json={"id_token": token, "token_type": "Bearer", "access_token": "unused"})


def provision(postgres, provider):
    wid, other, private = uuid4(), uuid4(), uuid4()
    with postgres.begin() as conn:
        uid = conn.scalar(text("INSERT INTO users(issuer, subject) VALUES (:i,:s) RETURNING id"),
                          {"i": ISSUER, "s": provider.subject})
        for w, label in [(wid, "Studio North"), (other, "Studio South"), (private, "Private")]:
            conn.execute(text("INSERT INTO workspaces(id,name) VALUES (:w,:n)"), {"w": w, "n": label})
            if w != private:
                conn.execute(text("INSERT INTO memberships(user_id,workspace_id,role) VALUES (:u,:w,'owner')"),
                             {"u": uid, "w": w})
        conn.execute(text("SELECT set_config('clipper.workspace_id', :w, true)"), {"w": str(wid)})
        for n in range(3):
            conn.execute(text("""INSERT INTO accounts(workspace_id, provider, external_id, label, timezone)
                        VALUES (:w,'youtube',:external,:label,'Asia/Kolkata')"""),
                         {"w": wid, "external": f"fixture-{n}", "label": f"Channel {n}"})
    return wid, other, private


@pytest.fixture
def flow(postgres, runtime, identity):
    provider = Provider(ORIGIN)
    workspaces = provision(postgres, provider)
    app = create_app(runtime, identity=identity, oidc=provider.config, transport=httpx.MockTransport(provider.response))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        yield client, provider, workspaces


def start(client, provider, wid):
    response = client.post(f"/auth/login/{wid}", headers={"origin": ORIGIN})
    assert response.status_code == 303 and provider.config.client_secret not in response.headers["location"]
    params = dict((k, v[0]) for k, v in parse_qs(urlsplit(response.headers["location"]).query).items())
    return provider.authorize(params)


def test_login_workspace_discovery_logout_and_replay(flow):
    client, provider, (wid, other, private) = flow
    assert client.post(f"/auth/login/{wid}", headers={"origin": ISSUER}).status_code == 403
    assert client.get("/api/v1/workspaces").status_code == 401
    callback = start(client, provider, wid)
    bound = client.cookies[FLOW]
    with TestClient(client.app, base_url=ORIGIN, follow_redirects=False) as stranger:
        assert stranger.get(callback).headers["location"] == "/?error=expired"
    result = client.get(callback)
    assert result.headers["location"] == f"/workspaces/{wid}" and FLOW not in client.cookies
    assert result.headers["referrer-policy"] == "no-referrer"
    assert provider.exchanges == 1
    token = client.cookies[COOKIE]
    assert {r["id"] for r in client.get("/api/v1/workspaces").json()} == {str(wid), str(other)}
    assert client.get(f"/api/v1/workspaces/{private}/accounts").status_code == 404
    client.cookies.set(FLOW, bound, domain="app.test")
    assert client.get(callback).headers["location"] == "/?error=expired"
    assert provider.exchanges == 1
    assert client.post("/auth/logout").status_code == 403
    assert client.post("/auth/logout", headers={"origin": ORIGIN}).status_code == 204
    assert COOKIE not in client.cookies
    client.cookies.set(COOKIE, token)
    assert client.get("/api/v1/workspaces").status_code == 401


@pytest.mark.parametrize("claims", [
    {"iss": "https://other.test"}, {"aud": "other"}, {"aud": ["test-app", "other"]},
    {"azp": "other"}, {"nonce": "other"}, {"exp": 1}, {"sub": "unknown"},
])
def test_invalid_identity_denied(flow, claims):
    client, provider, (wid, _, _) = flow
    provider.overrides.update(claims)
    response = client.get(start(client, provider, wid))
    assert response.headers["location"].endswith("?error=denied")
    assert COOKIE not in client.cookies


def test_recovery_and_mfa(flow, postgres):
    client, provider, (wid, _, private) = flow
    expired = start(client, provider, wid)
    with postgres.begin() as conn:
        conn.exec_driver_sql("UPDATE login_requests SET expires_at=now()-interval '1 second'")
    assert client.get(expired).headers["location"] == "/?error=expired"
    assert provider.exchanges == 0
    assert client.get(start(client, provider, private)).headers["location"].endswith("?error=denied")
    assert COOKIE not in client.cookies
    provider.unavailable = True
    assert client.get(start(client, provider, wid)).headers["location"].endswith("?error=unavailable")
    provider.unavailable = False
    provider.overrides["amr"] = ["pwd"]
    client.get(start(client, provider, wid))
    assert client.get(f"/api/v1/workspaces/{wid}/accounts").status_code == 403
    with pytest.raises(ValueError):
        replace(provider.config, token_url="http://identity.test/token")


@pytest.mark.skipif(os.getenv("CLIPPER_BROWSER_TESTS") != "1", reason="Enable built UI and Chrome tests explicitly")
def test_browser_sign_in_and_access_changes(runtime, postgres, identity, reader, fleet, operator, tmp_path):
    import socket
    import subprocess
    import threading
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from fastapi import Request
    from fastapi.responses import RedirectResponse
    import uvicorn

    root = Path(__file__).resolve().parents[2]
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
    provider = Provider(origin)
    provider.config = replace(provider.config, authorization_url=origin + "/fixture/authorize")
    wid, other, _ = provision(postgres, provider)
    import sqlite3
    from contextlib import closing
    from backend.database import SCHEMA_SQL
    from backend.tenant.snapshot import verify_library

    frozen = tmp_path / "offline"
    (frozen / "originals").mkdir(parents=True)
    snapshot = frozen / "test.db"
    stamp = "2026-12-28T05:30:00+05:30"
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.executescript(SCHEMA_SQL)
        db.execute("""INSERT INTO videos(id,title,filename,file_path,created_at,updated_at)
                      VALUES ('private-id','private-title','unknown.mp4','missing.mp4',?,?)""", (stamp, stamp))
    verify_library(runtime, wid, snapshot, frozen, tmp_path / "stage", "Asia/Kolkata")
    from cryptography.fernet import Fernet
    from backend.delivery import ledger
    from backend.delivery.grants import Google, SCOPES, Vault
    from backend.delivery.policy import Metadata, Rights
    from backend.tenant.database import workspace_transaction

    adapter = Google(origin, "test-client", "test-only", Vault(Fernet.generate_key()), httpx.MockTransport(provider.response))
    with workspace_transaction(fleet, wid) as c:
        actor = c.scalar(text("SELECT user_id FROM memberships WHERE workspace_id=:w"), {"w":wid})
        accounts = c.execute(text("SELECT id,external_id,label FROM accounts")).all()
        for a in accounts:
            adapter.attach(c,wid,actor,a.id,((a.external_id,a.label,None),{"access":"fixture","refresh":"unused"},3600,list(SCOPES)))
        c.execute(text("UPDATE accounts SET paused=false"))
        ledger.register_asset(c,wid,"test",sha256(b"offline").hexdigest(),7,
            Metadata(title="Studio fixture",description="",creator="lab",seconds=30,language="en",
                     style="test",niche="tutorial",score=99,made_for_kids=False,synthetic=False),
            Rights(owner="fixture",evidence="offline",commercial=True,derivatives=True,platforms=["youtube"],
                   territory="worldwide",expires=ledger.clock(c)+timedelta(days=3),modifications=[]),
            ready=True,qc=True)
        for name in ("Second", "Third"):
            ledger.register_asset(c,wid,"test",sha256(name.encode()).hexdigest(),7,
                Metadata(title=name,description="",creator="lab",seconds=30,language="en",
                         style="test",niche="tutorial",score=99,made_for_kids=False,synthetic=False),
                Rights(owner="fixture",evidence="offline",commercial=True,derivatives=True,platforms=["youtube"],
                       territory="worldwide",expires=ledger.clock(c)+timedelta(days=3),modifications=["fixture"]),
                ready=True,qc=True)
    app = create_app(reader, identity=identity, oidc=provider.config, distribution=operator,
                     transport=httpx.MockTransport(provider.response), frontend=root / "frontend/dist-tenant")

    @app.get("/fixture/authorize")
    def authorize(request: Request):
        return RedirectResponse(provider.authorize(dict(request.query_params)), 303)

    # Fixture only. No private keys leave the disposable test directory.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(hours=1)).sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (tmp_path / "tls.crt").write_bytes(cert.public_bytes(pem))
    (tmp_path / "tls.key").write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                                         serialization.NoEncryption()))
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error",
                            ssl_certfile=str(tmp_path / "tls.crt"), ssl_keyfile=str(tmp_path / "tls.key")))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        script = root / "tests/browser/tenant.mjs"
        with subprocess.Popen(["node", str(script), origin, str(wid), str(other), str(tmp_path)],
                              stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True) as runner:
            for step in runner.stdout:
                with postgres.begin() as conn:
                    if step.strip() == "expire":
                        conn.exec_driver_sql("UPDATE login_sessions SET created_at=now()-interval '2 hours', "
                                             "expires_at=now()-interval '1 hour'")
                    elif step.strip() == "billing":
                        conn.execute(text("UPDATE memberships SET role='billing' WHERE workspace_id=:w"), {"w": wid})
                    else:
                        raise AssertionError("Unknown browser action")
                runner.stdin.write("ok\n")
                runner.stdin.flush()
            assert runner.wait(timeout=60) == 0
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
