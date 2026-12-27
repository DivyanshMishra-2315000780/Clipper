"""Read-only v1 tenant application. Never mount the unauthenticated local API here."""
from typing import Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.tenant.database import workspace_transaction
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


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="Clipper Workspace API", version="1.0.0")

    @app.middleware("http")
    async def private_responses(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/api/v1/workspaces/{wid}/accounts")
    def accounts(request: Request, wid: UUID, cursor: UUID | None = None,
                 limit: int = Query(25, ge=1, le=100)) -> AccountPage:
        try:
            with workspace_transaction(engine, wid) as conn:
                digest = bind_session(conn, request.cookies.get(COOKIE))
                if not digest:
                    raise HTTPException(401, "Sign in required")
                session = conn.execute(text("""
                    SELECT m.role, s.mfa_verified FROM login_sessions s
                    LEFT JOIN memberships m ON m.user_id=s.user_id AND m.workspace_id=:wid
                    WHERE s.token_digest=:digest AND s.revoked_at IS NULL AND s.expires_at > now()
                """), {"digest": digest, "wid": wid}).one_or_none()
                if not session:
                    raise HTTPException(401, "Sign in required")
                if session.role is None:
                    raise HTTPException(404, "Workspace unavailable")
                if session.role not in {"owner", "administrator", "editor", "publisher", "analyst"}:
                    raise HTTPException(403, "Account access denied")
                if session.role in {"owner", "administrator", "publisher"} and not session.mfa_verified:
                    raise HTTPException(403, "Multi-factor authentication required")
                rows = conn.execute(text("""
                    SELECT id, provider, external_id, label, timezone, state, paused
                    FROM accounts WHERE workspace_id=:wid
                    AND (CAST(:cursor AS uuid) IS NULL OR id > CAST(:cursor AS uuid))
                    ORDER BY id LIMIT :size
                """), {"wid": wid, "cursor": cursor, "size": limit + 1}).mappings().all()
                return AccountPage(items=[Destination(**r) for r in rows[:limit]],
                                   next_cursor=rows[limit - 1]["id"] if len(rows) > limit else None)
        except (SQLAlchemyError, PermissionError) as exc:
            raise HTTPException(503, "Workspace service unavailable") from exc

    return app
