"""Same-origin operator controls. Never return grants, session URLs or license evidence."""

from hashlib import sha256
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import RedirectResponse
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, Field
from sqlalchemy.exc import IntegrityError

from backend.tenant.database import workspace_transaction
from backend.tenant.sessions import bind_session, COOKIE
from . import ledger as db
from .preview import reviewed_media
from .grants import Busy, Unavailable, disconnect
from .policy import Model, Rules, week, zone

ADMIN = {"owner", "administrator"}
PUBLISH = ADMIN | {"publisher"}
VIEW = PUBLISH | {"analyst", "editor"}
ROOT = "/api/v1/workspaces/{wid}"


class Lane(Model):
    id: UUID
    provider: str
    external_id: str
    label: str
    state: str
    timezone: str
    paused: bool
    rules: Rules
    rule_version: int
    error_code: str | None
    last_sync: AwareDatetime | None
    blocked_until: AwareDatetime | None
    avatar: str | None
    scopes: list[str] | None
    expires_at: AwareDatetime | None
    subject: str | None
    provider_stopped: bool
    next_due: AwareDatetime | None
    pending: int
    week: list[AwareDatetime]


class Task(Model):
    asset_id: UUID | None
    id: UUID
    account_id: UUID | None
    kind: str
    due_at: AwareDatetime
    run_at: AwareDatetime
    status: str
    progress: int
    attempt: int
    reason: str | None
    remote_id: str | None
    actual_visibility: str | None
    title: str | None


class Asset(Model):
    id: UUID
    title: str
    ready: bool
    qc: bool
    expires_at: AwareDatetime
    revoked: bool


class Operations(Model):
    previews: bool
    now: AwareDatetime
    timezone: str
    stopped: bool
    drill: bool
    google: bool
    external_transfer: bool
    accounts: list[Lane]
    assets: list[Asset]
    jobs: list[Task]
    stats: dict[str, float]


class Sample(Model):
    remote_id: str
    observed_at: AwareDatetime
    views: int | None
    likes: int | None
    comments: int | None


class Statement(Model):
    currency: str
    period: str
    amount: str
    kind: str
    revision: int


class Performance(Model):
    observations: list[Sample]
    statements: list[Statement] | None


class Folder(Model):
    id: UUID
    name: str
    parent: UUID | None
    assets: list[UUID]


class FolderChange(Model):
    name: str | None = Field(None, min_length=1, max_length=80)
    parent: UUID | None = None
    existing: UUID | None = None
    assets: list[UUID] = Field(default_factory=list, max_length=100)


class Configuration(Model):
    timezone: str
    rules: Rules


class Intent(Model):
    account_id: UUID
    asset_id: UUID
    due_at: AwareDatetime
    occurrence_key: str = Field(min_length=1, max_length=150)


class Batch(Model):
    items: list[Intent] = Field(min_length=1, max_length=50)


class Command(Model):
    action: Literal[
        "pause",
        "resume",
        "stop",
        "restart",
        "disconnect",
        "cancel",
        "approve",
        "reschedule",
        "sync",
        "revoke",
    ]
    target: UUID | None = None
    due_at: AwareDatetime | None = None


def router(engine, origin, google, access, archive_root=None):
    routes = APIRouter()

    def tx(wid):
        if not engine:
            raise HTTPException(503, "Distribution is not configured")
        return workspace_transaction(engine, wid)

    def trusted(req):
        if not origin or req.headers.get("origin") != origin:
            raise HTTPException(403, "Use the workspace application")

    def mutation(req, wid, key, payload, roles, handler):
        trusted(req)
        with tx(wid) as c:
            user = access(c, req, wid, roles)
            actor = user.user_id
            digest = sha256(json.dumps(jsonable_encoder(payload), sort_keys=True).encode()).hexdigest()
            db.execute(
                c, "SELECT pg_advisory_xact_lock(hashtextextended(:k,19))", k=str(wid) + str(actor) + str(key)
            )
            old = db.one(
                c,
                "SELECT digest,result FROM operator_events WHERE actor=:u AND request_id=:k",
                u=actor,
                k=str(key),
            )
            if old:
                if old["digest"] != digest:
                    raise HTTPException(409, "Idempotency key reused with different inputs")
                return old["result"]
            try:
                result = jsonable_encoder(handler(c, actor))
            except (ValueError, IntegrityError) as exc:
                message = str(exc) if type(exc) is ValueError else "Check input or conflicting records"
                raise HTTPException(409, message) from None
            db.execute(
                c,
                """INSERT INTO operator_events(workspace_id,actor,action,target,request_id,digest,result)
                VALUES(:w,:u,:a,:t,:k,:d,:r)""",
                w=wid,
                u=actor,
                a=payload["action"],
                t=payload.get("target"),
                k=str(key),
                d=digest,
                r=Jsonb(result),
            )
            return result

    @routes.get(ROOT + "/collections")
    def folders(request: Request, wid: UUID) -> list[Folder]:
        with tx(wid) as c:
            access(c, request, wid, VIEW)
            return [
                Folder(**row)
                for row in db.execute(
                    c,
                    """
                SELECT f.id,f.name,f.parent,ARRAY(SELECT a.asset FROM folder_assets a
                      WHERE a.folder=f.id ORDER BY a.asset) AS assets
                FROM asset_folders f ORDER BY f.name,f.id""",
                ).mappings()
            ]

    @routes.post(ROOT + "/collections")
    def organize(request: Request, wid: UUID, body: FolderChange, idempotency_key: UUID = Header()):
        def apply(c, actor):
            target = body.existing
            if target:
                if (
                    body.parent
                    or body.name
                    or not body.assets
                    or not db.one(c, "SELECT id FROM asset_folders WHERE id=:id", id=target)
                ):
                    raise ValueError("Select an existing collection and assets")
            else:
                if not body.name or not body.name.strip() or "/" in body.name:
                    raise ValueError("Enter a folder name without slashes")
                target = db.one(
                    c,
                    """INSERT INTO asset_folders(workspace_id,name,parent)
                               VALUES(:w,:n,:p) RETURNING id""",
                    w=wid,
                    n=body.name.strip(),
                    p=body.parent,
                )["id"]
            for asset in set(body.assets):
                db.execute(
                    c,
                    """INSERT INTO folder_assets(workspace_id,folder,asset)
                    VALUES(:w,:f,:a) ON CONFLICT DO NOTHING""",
                    w=wid,
                    f=target,
                    a=asset,
                )
            return dict(id=target)

        return mutation(
            request,
            wid,
            idempotency_key,
            dict(action="organize", **body.model_dump()),
            ADMIN | {"editor"},
            apply,
        )

    @routes.get(ROOT + "/assets/{asset}/preview")
    def preview(request: Request, wid: UUID, asset: UUID, poster: bool = False):
        with tx(wid) as c:
            access(c, request, wid, VIEW)
            row = db.one(
                c,
                """SELECT fingerprint,size_bytes FROM distribution_assets
                WHERE id=:a AND workspace_id=:w AND ready AND qc AND revoked_at IS NULL AND expires_at>now()""",
                a=asset,
                w=wid,
            )
        return reviewed_media(archive_root, wid, row, poster)

    @routes.get(ROOT + "/operations")
    def operations(request: Request, wid: UUID) -> Operations:
        with tx(wid) as c:
            access(c, request, wid, VIEW)
            now = db.clock(c)
            workspace = db.one(
                c,
                """SELECT stopped,timezone,EXISTS(SELECT FROM rehearsal_handoffs) AS drill
                         FROM workspaces WHERE id=:w""",
                w=wid,
            )
            accounts = db.execute(
                c,
                """SELECT a.id,a.provider,a.external_id,a.label,a.state,a.timezone,a.paused,
                a.rules,a.rule_version,a.error_code,a.last_sync,a.blocked_until,a.avatar,
                g.scopes,g.expires_at,g.subject,coalesce(p.stopped,true) AS provider_stopped,
                (SELECT min(j.due_at) FROM workflow_jobs j WHERE j.account_id=a.id AND j.kind='publish'
                 AND j.status IN ('scheduled','retry_wait')) AS next_due,
                (SELECT count(*) FROM workflow_jobs j WHERE j.account_id=a.id AND j.kind='publish'
                 AND j.status IN ('draft','awaiting_approval','scheduled','retry_wait','held')) AS pending
                FROM accounts a LEFT JOIN oauth_grants g ON a.grant_id=g.id
                LEFT JOIN provider_capacity p ON a.provider=p.provider ORDER BY a.provider,a.label,a.id""",
            ).mappings()
            lanes = []
            for row in accounts:
                rules = Rules.model_validate(row["rules"])
                lanes.append(dict(row, rules=rules, week=list(week(now, row["timezone"], rules))))
            jobs = (
                db.execute(
                    c,
                    """SELECT j.id,j.kind,j.account_id,j.due_at,j.status,j.attempt,j.progress,d.asset_id,
                j.reason,j.run_at,d.remote_id,d.actual_visibility,s.metadata->>'title' AS title
                FROM workflow_jobs j LEFT JOIN deliveries d ON d.id=j.id
                LEFT JOIN distribution_assets s ON s.id=d.asset_id
                ORDER BY (j.status IN ('claimed','transferring','processing')) DESC,j.updated_at DESC LIMIT 250""",
                )
                .mappings()
                .all()
            )
            assets = (
                db.execute(
                    c,
                    """SELECT id,metadata->>'title' AS title,ready,qc,expires_at,
                revoked_at IS NOT NULL AS revoked FROM distribution_assets ORDER BY created_at DESC LIMIT 200""",
                )
                .mappings()
                .all()
            )
            stats = db.one(
                c,
                """SELECT count(*) FILTER(WHERE status='dead_letter') AS dead,
                count(*) FILTER(WHERE status='unknown') AS unknown,
                count(*) FILTER(WHERE lease_until>now()) AS active,
                coalesce(max(extract(epoch from now()-run_at)) FILTER(WHERE status IN ('scheduled','retry_wait')
                AND run_at<=now()),0) AS lag FROM workflow_jobs""",
            )
            return dict(
                workspace,
                previews=archive_root is not None,
                accounts=lanes,
                assets=assets,
                jobs=jobs,
                stats=stats,
                google=bool(google) and not workspace["drill"],
                external_transfer=False,
                now=now,
            )

    @routes.get(ROOT + "/accounts/{aid}/performance")
    def performance(request: Request, wid: UUID, aid: UUID) -> Performance:
        with tx(wid) as c:
            user = access(c, request, wid, ADMIN | {"publisher", "analyst"})
            if not db.one(c, "SELECT id FROM accounts WHERE id=:a", a=aid):
                raise HTTPException(404, "Destination unavailable")
            rows = (
                db.execute(
                    c,
                    """
                SELECT remote_id,observed_at,counters->>'viewCount' AS views,
                       counters->>'likeCount' AS likes,counters->>'commentCount' AS comments
                FROM account_samples WHERE account_id=:a
                ORDER BY observed_at DESC, id LIMIT 250
            """,
                    a=aid,
                )
                .mappings()
                .all()
            )
            statements = None
            if user.role in ADMIN:
                statements = (
                    db.execute(
                        c,
                        """
                    SELECT currency,CAST(period AS text) AS period,CAST(amount AS text) AS amount,kind,revision
                    FROM (SELECT DISTINCT ON (statement_key) currency,period,amount,kind,revision,statement_key
                          FROM account_revenue WHERE account_id=:a
                          ORDER BY statement_key,revision DESC) latest
                    ORDER BY period DESC,statement_key LIMIT 100
                """,
                        a=aid,
                    )
                    .mappings()
                    .all()
                )
            return Performance(observations=rows, statements=statements)

    @routes.post(ROOT + "/connections/youtube/start")
    def connect(request: Request, wid: UUID, reconnect: UUID | None = None):
        trusted(request)
        if not google:
            raise HTTPException(503, "YouTube OAuth is not configured")
        with tx(wid) as c:
            user = access(c, request, wid, ADMIN)
            try:
                url = google.start(
                    c, wid, user.user_id, bind_session(c, request.cookies.get(COOKIE)), reconnect
                )
            except (ValueError, Unavailable):
                raise HTTPException(404, "Channel unavailable") from None
            return RedirectResponse(url, 303)

    @routes.get("/connections/youtube/callback", include_in_schema=False)
    def callback(request: Request):
        if not google:
            raise HTTPException(503, "YouTube OAuth is not configured")
        state = request.query_params.get("state", "")
        try:
            wid = UUID(state.split(".")[0])
            with tx(wid) as c:
                user = access(c, request, wid, ADMIN)
                verifier, reconnect = google.consume(
                    c, user.user_id, bind_session(c, request.cookies.get(COOKIE)), state
                )
            if "error" in request.query_params or not request.query_params.get("code"):
                raise Unavailable()
            result = google.exchange(request.query_params["code"], verifier)
            with tx(wid) as c:
                user = access(c, request, wid, ADMIN)
                google.attach(c, wid, user.user_id, reconnect, result)
            return RedirectResponse(f"/workspaces/{wid}?connection=ready", 303)
        except (ValueError, Unavailable, Busy, IntegrityError, HTTPException):
            return RedirectResponse("/?connection=denied", 303)

    @routes.patch(ROOT + "/accounts/{aid}/rules")
    def configure(
        request: Request,
        wid: UUID,
        aid: UUID,
        body: Configuration,
        if_match: int = Header(),
        idempotency_key: UUID = Header(),
    ):
        def update(c, actor):
            zone(body.timezone)
            row = db.one(
                c,
                """UPDATE accounts SET rules=:rules,timezone=:tz,rule_version=rule_version+1,
                updated_at=now() WHERE id=:a AND rule_version=:version RETURNING rule_version""",
                a=aid,
                version=if_match,
                rules=Jsonb(body.rules.model_dump(mode="json")),
                tz=body.timezone,
            )
            if not row:
                raise ValueError("Rules changed or destination unavailable. Refresh before saving.")
            return row

        return mutation(
            request,
            wid,
            idempotency_key,
            dict(action="rules", target=aid, body=body, version=if_match),
            ADMIN,
            update,
        )

    @routes.post(ROOT + "/rules/preview")
    def preview(request: Request, wid: UUID, body: Intent):
        trusted(request)
        with tx(wid) as c:
            access(c, request, wid, VIEW)
            try:
                _, issues = db.route(c, body.account_id, body.asset_id, body.due_at)
            except ValueError:
                raise HTTPException(422, "Select an available account and asset") from None
            return dict(eligible=not issues, reasons=issues)

    @routes.post(ROOT + "/deliveries/batch", status_code=202)
    def batch(request: Request, wid: UUID, body: Batch, idempotency_key: UUID = Header()):
        def submit(c, actor):
            results = []
            for item in body.items:
                try:
                    with c.begin_nested():
                        jid = db.schedule(
                            c, wid, item.account_id, item.asset_id, item.due_at, item.occurrence_key
                        )
                    results.append(dict(id=jid))
                except (ValueError, IntegrityError) as exc:
                    results.append(dict(error=str(exc) if type(exc) is ValueError else "Conflicting intent"))
            return results

        return mutation(
            request, wid, idempotency_key, dict(action="schedule", items=body.items), PUBLISH, submit
        )

    @routes.post(ROOT + "/commands")
    def command(request: Request, wid: UUID, body: Command, idempotency_key: UUID = Header()):
        act = body.action
        roles = PUBLISH if act in {"approve", "cancel", "reschedule", "pause", "stop", "sync"} else ADMIN

        def apply(c, actor):
            target = body.target
            if act not in {"pause", "stop", "cancel", "revoke", "disconnect"} and db.one(
                c, "SELECT workspace_id FROM rehearsal_handoffs WHERE workspace_id=:w", w=wid
            ):
                raise ValueError("Delivery is suspended for this rehearsal")
            if act in {"stop", "restart"}:
                db.execute(
                    c,
                    "UPDATE workspaces SET stopped=:stop,updated_at=now() WHERE id=:w",
                    stop=act == "stop",
                    w=wid,
                )
            elif not target:
                raise ValueError("Select a destination or delivery")
            elif act == "disconnect":
                disconnect(c, target)
            elif act in {"pause", "resume"}:
                row = db.one(
                    c,
                    """UPDATE accounts SET paused=:paused,updated_at=now()
                     WHERE id=:a AND (:paused OR (state='connected' AND grant_id IS NOT NULL)) RETURNING id""",
                    a=target,
                    paused=act == "pause",
                )
                if not row:
                    raise ValueError("Connect this account before resuming")
            elif act == "sync":
                if not db.one(
                    c,
                    "SELECT id FROM accounts WHERE id=:a AND state='connected' AND grant_id IS NOT NULL",
                    a=target,
                ):
                    raise ValueError("Connect this destination first")
                return dict(id=db.enqueue(c, wid, "sync", target, str(idempotency_key), db.clock(c), target))
            elif act == "revoke":
                if not db.execute(
                    c, "UPDATE distribution_assets SET revoked_at=now() WHERE id=:id", id=target
                ).rowcount:
                    raise ValueError("Asset unavailable")
            else:
                db.change(c, target, act, actor, body.due_at)
            return dict(ok=True)

        return mutation(request, wid, idempotency_key, body.model_dump(), roles, apply)

    return routes
