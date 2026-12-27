"""Session boundary for a trusted identity adapter. No client-supplied identity claims."""
from hashlib import sha256
import re
import secrets
from uuid import UUID

from fastapi import Response
from sqlalchemy import text
from sqlalchemy.engine import Connection


COOKIE = "__Host-clipper"
LIFETIME = 3600


def bind_session(conn: Connection, token: str | None) -> bytes | None:
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    digest = sha256(token.encode("ascii")).digest()
    conn.execute(text("SELECT set_config('clipper.session_digest', :digest, true)"), {"digest": digest.hex()})
    return digest


def issue_verified_session(conn: Connection, response: Response, *, issuer: str, subject: str,
                           mfa: bool, workspace_id: UUID):
    """Call only from a verified OIDC callback with a separate session-writer role."""
    token = secrets.token_urlsafe(32)
    digest = bind_session(conn, token)
    inserted = conn.execute(text("""
        INSERT INTO login_sessions(user_id, token_digest, mfa_verified, expires_at)
        SELECT id, :digest, :mfa, now() + make_interval(secs => :seconds)
        FROM users WHERE issuer=:issuer AND subject=:subject
        AND EXISTS (
            SELECT 1 FROM memberships WHERE user_id=users.id AND workspace_id=CAST(:wid AS uuid)
        )
    """), dict(digest=digest, mfa=mfa, seconds=LIFETIME, issuer=issuer, subject=subject, wid=workspace_id))
    if inserted.rowcount != 1:
        raise PermissionError("Unknown identity")
    response.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="lax", path="/", max_age=LIFETIME)
    response.headers["Cache-Control"] = "no-store"


def revoke_session(conn: Connection, token: str):
    digest = bind_session(conn, token)
    if digest:
        conn.execute(text("""
            UPDATE login_sessions SET revoked_at=now(), updated_at=now()
            WHERE token_digest=:digest AND revoked_at IS NULL
        """), {"digest": digest})
