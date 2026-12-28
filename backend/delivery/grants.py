"""Explicit Google web-server grant. No implicit browser or external authorization."""

from base64 import urlsafe_b64encode
from datetime import timedelta
from hashlib import sha256
import json
import secrets
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
import httpx

from backend.tenant.database import workspace_transaction
from .ledger import clock, execute, one

SCOPES = (
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
)
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3/"


class Unavailable(Exception):
    pass


class Busy(Exception):
    pass


class Vault:
    """Local envelope encryption. Inject an operator-managed wrapping key, never the legacy key."""

    def __init__(self, key):
        self.wrapper = Fernet(key)

    def seal(self, binding, value):
        data_key = Fernet.generate_key()
        wrapped = self.wrapper.encrypt(data_key)
        payload = json.dumps([str(binding), value]).encode()
        return wrapped + b"." + Fernet(data_key).encrypt(payload)

    def open(self, binding, blob):
        try:
            wrapped, ciphertext = blob.split(b".", 1)
            target, data = json.loads(Fernet(self.wrapper.decrypt(wrapped)).decrypt(ciphertext))
            if target == str(binding):
                return data
        except (InvalidToken, ValueError, AttributeError, TypeError):
            pass
        raise Unavailable("Reconnection required")


def require_active_workspace(c, wid):
    # Serialize connection changes with the exclusive handoff lock.
    execute(c, "SELECT pg_advisory_xact_lock_shared(hashtextextended(:w,0))", w=str(wid))
    if one(c, "SELECT workspace_id FROM rehearsal_handoffs WHERE workspace_id=:w", w=wid):
        raise Unavailable("Connections are disabled throughout the handoff drill")


class Google:
    def __init__(self, origin, client_id, secret, vault, transport=None):
        parts = urlsplit(origin)
        if not (
            parts.scheme == "https"
            and parts.hostname
            and origin == "https://" + parts.netloc
            and not parts.username
            and client_id
            and secret
        ):
            raise ValueError("Configure Google web credentials and a fixed HTTPS origin")
        self.callback = origin + "/connections/youtube/callback"
        self.client_id, self.secret, self.vault = client_id, secret, vault
        self.transport = transport

    def request(self, method, url, **kw):
        try:
            with httpx.Client(transport=self.transport, trust_env=False, timeout=12) as client:
                return client.request(method, url, **kw)
        except httpx.HTTPError:
            raise Busy("YouTube unavailable") from None

    def start(self, c, wid, actor, session, reconnect=None):
        require_active_workspace(c, wid)
        if reconnect and not one(
            c, "SELECT id FROM accounts WHERE id=:a AND provider='youtube'", a=reconnect
        ):
            raise ValueError("Destination unavailable")
        state = str(wid) + "." + secrets.token_urlsafe(32)
        digest = sha256(state.encode()).digest()
        verifier = secrets.token_urlsafe(64)
        execute(
            c,
            """INSERT INTO oauth_flows(workspace_id,actor,provider,state_digest,session_digest,
            verifier,redirect_uri,reconnect_id,expires_at)
            VALUES(:w,:u,'youtube',:d,:s,:v,:uri,:a,now()+interval '10 minutes')""",
            w=wid,
            u=actor,
            d=digest,
            s=session,
            v=self.vault.seal(digest.hex(), verifier),
            uri=self.callback,
            a=reconnect,
        )
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
            dict(
                response_type="code",
                client_id=self.client_id,
                redirect_uri=self.callback,
                scope=" ".join(SCOPES),
                access_type="offline",
                prompt="consent select_account",
                state=state,
                code_challenge_method="S256",
                code_challenge=urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="),
            )
        )

    def consume(self, c, actor, session, state):
        digest = sha256(state.encode()).digest()
        flow = one(
            c,
            """UPDATE oauth_flows SET consumed_at=clock_timestamp() WHERE state_digest=:d
            AND actor=:u AND session_digest=:s AND provider='youtube' AND redirect_uri=:uri
            AND expires_at>clock_timestamp() AND consumed_at IS NULL RETURNING verifier,reconnect_id""",
            d=digest,
            u=actor,
            s=session,
            uri=self.callback,
        )
        if not flow:
            raise Unavailable("Expired or invalid authorization")
        return self.vault.open(digest.hex(), flow["verifier"]), flow["reconnect_id"]

    def tokens(self, fields, previous=None):
        res = self.request(
            "POST", TOKEN, data=dict(fields, client_id=self.client_id, client_secret=self.secret)
        )
        if res.status_code == 429 or res.status_code >= 500:
            raise Busy("Token service unavailable")
        try:
            obj = res.json()
            scopes = obj.get("scope", " ".join(SCOPES) if previous else "").split()
            refresh = obj.get("refresh_token") or previous
            if (
                res.status_code != 200
                or obj["token_type"].lower() != "bearer"
                or not refresh
                or not obj["access_token"]
                or not set(SCOPES) <= set(scopes)
                or int(obj["expires_in"]) <= 0
            ):
                raise Unavailable("Reconnect with upload and channel permissions")
            return dict(access=obj["access_token"], refresh=refresh), int(obj["expires_in"]), scopes
        except (ValueError, TypeError, AttributeError, KeyError):
            raise Unavailable("Incomplete token response") from None

    def identify(self, access):
        res = self.request(
            "GET",
            API + "channels",
            headers={"Authorization": "Bearer " + access},
            params={"part": "id,snippet", "mine": "true", "maxResults": 50},
        )
        if res.status_code == 429 or res.status_code >= 500:
            raise Busy("Channel service unavailable")
        try:
            data = res.json()
            (channel,) = data["items"]
            if res.status_code != 200 or data.get("nextPageToken") or not channel["id"].strip():
                raise Unavailable("Choose one YouTube channel")
            snippet = channel["snippet"]
            return (
                channel["id"],
                snippet["title"],
                snippet.get("thumbnails", {}).get("default", {}).get("url"),
            )
        except (KeyError, TypeError, AttributeError, ValueError):
            raise Unavailable("Could not verify a single YouTube channel") from None

    def exchange(self, code, verifier):
        tokens, ttl, scopes = self.tokens(
            dict(
                code=code, code_verifier=verifier, grant_type="authorization_code", redirect_uri=self.callback
            )
        )
        return self.identify(tokens["access"]), tokens, ttl, scopes

    def attach(self, c, wid, actor, reconnect, result):
        (channel, label, avatar), tokens, ttl, scopes = result
        require_active_workspace(c, wid)
        execute(c, "SELECT pg_advisory_xact_lock(hashtextextended(:key,11))", key=str(wid) + channel)
        old = one(
            c,
            "SELECT id,grant_id FROM accounts WHERE provider='youtube' AND external_id=:x FOR UPDATE",
            x=channel,
        )
        if (old and reconnect != old["id"]) or (reconnect and not old):
            raise Unavailable("Select the matching channel to reconnect")
        grant = uuid4()
        execute(
            c,
            """INSERT INTO oauth_grants(id,workspace_id,provider,subject,vault,scopes,expires_at)
            VALUES(:g,:w,'youtube',:subject,:blob,:scopes,clock_timestamp()+make_interval(secs=>:ttl))""",
            g=grant,
            w=wid,
            subject=channel,
            blob=self.vault.seal(grant, tokens),
            scopes=scopes,
            ttl=ttl,
        )
        if old:
            execute(
                c,
                """UPDATE accounts SET grant_id=:g,state='connected',paused=true,label=:label,
                avatar=:avatar,error_code=NULL,updated_at=now(),rule_version=rule_version+1 WHERE id=:a""",
                a=reconnect,
                g=grant,
                label=label,
                avatar=avatar,
            )
            retire_unused(c, old["grant_id"])
            account = reconnect
        else:
            account = one(
                c,
                """INSERT INTO accounts(workspace_id,provider,external_id,grant_id,label,avatar,timezone,state)
                SELECT id,'youtube',:x,:g,:label,:avatar,timezone,'connected' FROM workspaces WHERE id=:w
                RETURNING id""",
                w=wid,
                x=channel,
                g=grant,
                label=label,
                avatar=avatar,
            )["id"]
        execute(
            c,
            "INSERT INTO operator_events(workspace_id,actor,action,target) VALUES(:w,:u,'connected',:a)",
            w=wid,
            u=actor,
            a=account,
        )
        return account

    def refresh(self, engine, wid, gid, force=False):
        with workspace_transaction(engine, wid) as c:
            grant = one(c, "SELECT * FROM oauth_grants WHERE id=:g AND revoked_at IS NULL FOR UPDATE", g=gid)
            if not grant:
                raise Unavailable("Grant unavailable")
            tokens = self.vault.open(gid, grant["vault"])
            now = clock(c)
            if not force and grant["expires_at"] > now + timedelta(seconds=60):
                return tokens["access"]
            if grant["refreshing_until"] and grant["refreshing_until"] > now:
                raise Busy("Grant refresh in progress")
            version = one(
                c,
                """UPDATE oauth_grants SET refreshing_until=now()+interval '90 seconds',
                version=version+1 WHERE id=:g RETURNING version""",
                g=gid,
            )["version"]
        try:
            new, ttl, scopes = self.tokens(
                dict(grant_type="refresh_token", refresh_token=tokens["refresh"]), tokens["refresh"]
            )
            if self.identify(new["access"])[0] != grant["subject"]:
                raise Unavailable("Channel changed")
        except Unavailable:
            with workspace_transaction(engine, wid) as c:
                if one(
                    c, "SELECT id FROM oauth_grants WHERE id=:g AND version=:v FOR UPDATE", g=gid, v=version
                ):
                    revoke_local(c, gid)
            raise
        except Busy:
            with workspace_transaction(engine, wid) as c:
                execute(
                    c,
                    "UPDATE oauth_grants SET refreshing_until=NULL WHERE id=:g AND version=:v",
                    g=gid,
                    v=version,
                )
            raise
        with workspace_transaction(engine, wid) as c:
            if not execute(
                c,
                """UPDATE oauth_grants SET vault=:blob,scopes=:scopes,refreshing_until=NULL,
                expires_at=now()+make_interval(secs=>:ttl),updated_at=now()
                WHERE id=:g AND version=:v AND revoked_at IS NULL""",
                blob=self.vault.seal(gid, new),
                scopes=scopes,
                ttl=ttl,
                g=gid,
                v=version,
            ).rowcount:
                raise Unavailable("Grant changed")
        return new["access"]

    def revoke_remote(self, refresh_token):
        result = self.request("POST", "https://oauth2.googleapis.com/revoke", data={"token": refresh_token})
        if result.status_code != 200:
            raise Unavailable("Remote revocation unconfirmed")


def revoke_local(c, gid):
    execute(
        c,
        """UPDATE oauth_grants SET revoked_at=now(),vault=NULL,version=version+1
               WHERE id=:g""",
        g=gid,
    )
    execute(
        c,
        """UPDATE accounts SET paused=true,state='reconnect_required',error_code='Reconnect required',
            updated_at=now() WHERE grant_id=:g""",
        g=gid,
    )


def retire_unused(c, gid):
    if gid and not one(c, "SELECT id FROM accounts WHERE grant_id=:g", g=gid):
        revoke_local(c, gid)


def disconnect(c, account):
    old = one(c, "SELECT grant_id FROM accounts WHERE id=:a FOR UPDATE", a=account)
    if not old:
        raise ValueError("Account unavailable")
    execute(
        c,
        """UPDATE accounts SET grant_id=NULL,paused=true,state='revoked',rule_version=rule_version+1,
        updated_at=now() WHERE id=:a""",
        a=account,
    )
    execute(
        c, "UPDATE oauth_flows SET consumed_at=now() WHERE reconnect_id=:a AND consumed_at IS NULL", a=account
    )
    retire_unused(c, old["grant_id"])
