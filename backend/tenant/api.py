"""Workspace catalog and sign-in application. Never mount the unauthenticated local API here."""
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

import httpx

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.delivery.routes import router
from backend.tenant.auth import auth_routes
from backend.tenant.oidc import OIDC
from backend.tenant.database import restricted_transaction, workspace_transaction
from backend.tenant.sessions import COOKIE, bind_session


class Destination(BaseModel):
    id: UUID
    provider: str
    external_id: str
    label: str
    timezone: str
    state: Literal["reconnect_required", "connected", "revoked"]
    paused: bool


class AccountPage(BaseModel):
    items: list[Destination]
    next_cursor: UUID | None


class Workspace(BaseModel):
    id: UUID
    name: str
    role: str
    distribution: bool = False


class Rehearsal(BaseModel):
    recorded_at: datetime
    sources: int
    projects: int
    assets: int
    missing_assets: int
    skipped_slots: int
    unassigned_posts: int
    paused_accounts: int


def _check_access(conn: Connection, request: Request, wid: UUID, allowed: set[str]):
    digest = bind_session(conn, request.cookies.get(COOKIE))
    if not digest:
        raise HTTPException(401, "Sign in required")
    session = conn.execute(text("""
        SELECT m.role, s.mfa_verified, s.user_id FROM login_sessions s
        LEFT JOIN memberships m ON m.user_id=s.user_id AND m.workspace_id=:wid
        WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at > now()
    """), {"digest": digest, "wid": wid}).one_or_none()
    if not session:
        raise HTTPException(401, "Sign in required")
    if session.role is None:
        raise HTTPException(404, "Workspace unavailable")
    if session.role not in allowed:
        raise HTTPException(403, "Account access denied")
    if session.role in {"owner", "administrator", "publisher"} and not session.mfa_verified:
        raise HTTPException(403, "Multi-factor authentication required")
    return session


def create_app(engine: Engine, *, identity: Engine | None = None, oidc: OIDC | None = None,
               distribution: Engine | None = None, google=None,
               transport: httpx.BaseTransport | None = None, frontend: Path | None = None, archive_root: Path | None = None) -> FastAPI:
    app = FastAPI(title="Clipper Workspace API", version="1.0.0")

    app.include_router(router(distribution,oidc.origin if oidc else None,google,_check_access,archive_root))
    if (identity is None) != (oidc is None):
        raise ValueError("Configure both the identity engine and issuer")
    if identity and oidc:
        app.include_router(auth_routes(identity, oidc, transport))

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(PermissionError)
    async def unavailable(request: Request, exc: Exception):
        return JSONResponse({"detail": "Workspace service unavailable"}, status_code=503)

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Referrer-Policy"] = "no-referrer" if request.url.path.startswith(("/auth/", "/connections/")) else "same-origin"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https://yt3.ggpht.com https://yt3.googleusercontent.com; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        return response

    @app.get("/api/v1/workspaces")
    def workspaces(request: Request) -> list[Workspace]:
        with restricted_transaction(engine) as conn:
            digest = bind_session(conn, request.cookies.get(COOKIE))
            if not digest:
                raise HTTPException(401, "Sign in required")
            user = conn.scalar(text("""
                SELECT user_id FROM login_sessions WHERE token_digest=:digest
                AND revoked_at IS NULL AND expires_at > now()
            """), {"digest": digest})
            if not user:
                raise HTTPException(401, "Sign in required")
            rows = conn.execute(text("""
                SELECT w.id, w.name, m.role FROM workspaces w
                JOIN memberships m ON m.workspace_id=w.id WHERE m.user_id=:uid
                ORDER BY w.name, w.id
            """), {"uid": user})
            return [Workspace(**row,distribution=distribution is not None) for row in rows.mappings()]

    @app.get("/api/v1/workspaces/{wid}/accounts")
    def accounts(request: Request, wid: UUID, cursor: UUID | None = None,
                 limit: int = Query(25, ge=1, le=100)) -> AccountPage:
        with workspace_transaction(engine, wid) as conn:
            _check_access(conn, request, wid, {"owner", "administrator", "editor", "publisher", "analyst"})
            rows = conn.execute(text("""
                SELECT id, provider, external_id, label, timezone, state, paused
                FROM accounts WHERE workspace_id=:wid
                AND (CAST(:cursor AS uuid) IS NULL OR id > CAST(:cursor AS uuid))
                ORDER BY id LIMIT :size
            """), {"wid": wid, "cursor": cursor, "size": limit + 1}).mappings().all()
            return AccountPage(items=[Destination(**r) for r in rows[:limit]],
                               next_cursor=rows[limit - 1]["id"] if len(rows) > limit else None)

    @app.get("/api/v1/workspaces/{wid}/rehearsal")
    def rehearsal(request: Request, wid: UUID) -> Rehearsal | None:
        with workspace_transaction(engine, wid) as conn:
            _check_access(conn, request, wid, {"owner", "administrator"})
            row = conn.execute(text("""
                SELECT recorded_at, sources, projects, assets, missing_assets, skipped_slots,
                       unassigned_posts, paused_accounts
                FROM rehearsal_receipts WHERE workspace_id=:wid
            """), {"wid": wid}).mappings().one_or_none()
            return Rehearsal(**row) if row else None

    if frontend is not None:
        if not (frontend / "tenant.html").is_file():
            raise ValueError("Build the tenant frontend first")
        app.mount("/assets", StaticFiles(directory=frontend / "assets"), name="tenant-assets")

        @app.get("/", include_in_schema=False)
        @app.get("/workspaces/{wid:uuid}", include_in_schema=False)
        def shell():
            return FileResponse(frontend / "tenant.html")

    return app
