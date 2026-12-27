"""Workspace sign-in and sign-out. Browser redirects never include provider errors."""
from hashlib import sha256
import re
import secrets
from uuid import UUID

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.tenant.database import restricted_transaction, workspace_transaction
from backend.tenant.oidc import OIDC
from backend.tenant.sessions import COOKIE, issue_verified_session, revoke_session

FLOW = "__Host-clipper-login"


def _state(conn, state: str):
    digest = sha256(state.encode()).digest()
    conn.execute(text("SELECT set_config('clipper.login_state', :state, true)"), {"state": digest.hex()})
    return digest


def _clear(response, key):
    response.delete_cookie(key, path="/", secure=True, httponly=True, samesite="lax")


def auth_routes(identity: Engine, oidc: OIDC, transport: httpx.BaseTransport | None = None):
    router = APIRouter(prefix="/auth")

    def require_origin(request: Request):
        if request.headers.getlist("origin") != [oidc.origin]:
            raise HTTPException(403, "Use the sign-in page for this workspace")

    @router.post("/login/{wid}")
    def login(wid: UUID, request: Request):
        require_origin(request)
        state, verifier, nonce = (secrets.token_urlsafe(32) for _ in range(3))
        with restricted_transaction(identity) as conn:
            conn.execute(text("""
                INSERT INTO login_requests(state_digest, verifier_digest, nonce_digest,
                    requested_workspace, issuer, client_id, redirect_uri)
                VALUES (:state, :verifier, :nonce, :wid, :issuer, :client, :redirect)
            """), {"state": _state(conn, state), "verifier": sha256(verifier.encode()).digest(),
                   "nonce": sha256(nonce.encode()).digest(), "wid": wid, "issuer": oidc.issuer,
                   "client": oidc.client_id, "redirect": oidc.redirect_uri})
        response = RedirectResponse(oidc.authorization(state, verifier, nonce), 303)
        response.set_cookie(FLOW, state + "." + verifier, max_age=600, secure=True, httponly=True, samesite="lax", path="/")
        return response

    @router.get("/callback")
    def callback(request: Request):
        params = request.query_params
        state = params.get("state", "")
        bound_state, _, verifier = request.cookies.get(FLOW, "").partition(".")
        if (bound_state != state or len(params.getlist("state")) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{43}", state)
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", verifier)):
            return RedirectResponse("/?error=expired", 303)
        # Commit consumption before contacting the provider. A failed or raced
        # exchange must start a new handshake, even on another API replica.
        with restricted_transaction(identity) as conn:
            binding = conn.execute(text("""
                UPDATE login_requests SET consumed_at=now()
                WHERE state_digest=:state AND verifier_digest=:verifier AND issuer=:issuer
                  AND client_id=:client AND redirect_uri=:redirect
                  AND consumed_at IS NULL AND expires_at > now()
                RETURNING requested_workspace, nonce_digest
            """), {"state": _state(conn, state), "verifier": sha256(verifier.encode()).digest(),
                   "issuer": oidc.issuer, "client": oidc.client_id, "redirect": oidc.redirect_uri}).one_or_none()
        if not binding:
            return RedirectResponse("/?error=expired", 303)
        wid = binding.requested_workspace
        target = f"/workspaces/{wid}"
        try:
            if ("error" in params or len(params.getlist("code")) != 1 or not params["code"]
                    or len(params.getlist("iss")) > 1 or params.get("iss", oidc.issuer) != oidc.issuer):
                raise ValueError("Sign-in declined")
            with httpx.Client(timeout=10, trust_env=False, transport=transport) as client:
                subject, mfa = oidc.authenticate(client, params["code"], verifier, binding.nonce_digest)
            response = RedirectResponse(target, 303)
            with workspace_transaction(identity, wid) as conn:
                revoke_session(conn, request.cookies.get(COOKIE, ""))
                issue_verified_session(conn, response, issuer=oidc.issuer, subject=subject, mfa=mfa,
                                       workspace_id=wid)
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError, KeyError, OverflowError, PermissionError):
            response = RedirectResponse(target + "?error=denied", 303)
        except (httpx.HTTPError, SQLAlchemyError):
            response = RedirectResponse(target + "?error=unavailable", 303)
        _clear(response, FLOW)
        return response

    @router.post("/logout", status_code=204)
    def logout(request: Request):
        require_origin(request)
        with restricted_transaction(identity) as conn:
            revoke_session(conn, request.cookies.get(COOKIE, ""))
            # Logging out also invalidates the pending handoff for this browser.
            pending, _, verifier = request.cookies.get(FLOW, "").partition(".")
            if re.fullmatch(r"[A-Za-z0-9_-]{43}", pending):
                conn.execute(text("""
                    UPDATE login_requests SET consumed_at=now()
                    WHERE state_digest=:state AND verifier_digest=:verifier AND consumed_at IS NULL
                """), {"state": _state(conn, pending), "verifier": sha256(verifier.encode()).digest()})
        response = Response(status_code=204)
        _clear(response, COOKIE)
        _clear(response, FLOW)
        return response

    return router
