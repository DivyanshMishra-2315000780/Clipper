"""PostgreSQL is authoritative. Each callable runs inside a scoped, short transaction."""

from datetime import timedelta
import random

from sqlalchemy import text
from psycopg.types.json import Jsonb

from .policy import Metadata, Rights, Rules, approval, collisions, reasons


def one(c, sql, **params):
    return c.execute(text(sql), params).mappings().one_or_none()


def execute(c, sql, **params):
    return c.execute(text(sql), params)


def clock(c):
    return c.scalar(text("SELECT clock_timestamp()"))


def register_asset(
    c, wid, source, fingerprint, size, metadata: Metadata, rights: Rights, *, ready=False, qc=False
):
    """For a trusted renderer after validating media bytes. Browser callers cannot attest QC."""
    return one(
        c,
        """INSERT INTO distribution_assets
        (workspace_id,source_ref,fingerprint,size_bytes,metadata,rights,expires_at,ready,qc)
        VALUES(:w,:s,:f,:n,:m,:r,:expires,:ready,:qc) RETURNING id""",
        w=wid,
        s=source,
        f=fingerprint,
        n=size,
        m=Jsonb(metadata.model_dump(mode="json")),
        r=Jsonb(rights.model_dump(mode="json")),
        expires=rights.expires,
        ready=ready,
        qc=qc,
    )["id"]


def enqueue(c, wid, kind, target, key, due, account=None, priority=0, status="scheduled", parents=()):
    if due.utcoffset() is None or not key:
        raise ValueError("Use an explicit instant and idempotency key")
    job = one(
        c,
        """INSERT INTO workflow_jobs(workspace_id,kind,target,account_id,idem,due_at,run_at,priority,status)
        VALUES(:w,:k,:t,:a,:key,:due,:due,:priority,:status)
        ON CONFLICT(workspace_id,kind,idem) DO NOTHING RETURNING id""",
        w=wid,
        k=kind,
        t=target,
        a=account,
        key=key,
        due=due,
        priority=priority,
        status=status,
    )
    if not job:
        old = one(c, "SELECT * FROM workflow_jobs WHERE kind=:kind AND idem=:key", kind=kind, key=key)
        if (old["account_id"], old["target"], old["due_at"]) != (account, target, due):
            raise ValueError("Idempotency key already used")
        return old["id"]
    for parent in parents:
        execute(
            c,
            "INSERT INTO dependencies(workspace_id,job_id,parent_id) VALUES(:w,:j,:p)",
            w=wid,
            j=job["id"],
            p=parent,
        )
    return job["id"]


DETAIL = """
    SELECT j.*, d.asset_id,d.grant_id,d.visibility,d.approval_hash,d.approval_until,d.rule_version,
        d.timezone,d.cost_micros,d.session_ref,d.committed_bytes,d.remote_id,d.occurrence_key,
        a.provider,a.external_id,a.rules,a.paused,a.state,a.timezone AS current_timezone,a.grant_id AS current_grant,
        a.rule_version AS current_version, w.stopped OR EXISTS (
            SELECT FROM rehearsal_handoffs h WHERE h.workspace_id=w.id) AS stopped,
        coalesce(p.stopped,true) AS project_stopped, g.scopes,g.subject,g.revoked_at,g.vault IS NOT NULL AS has_secret,
        s.fingerprint,s.metadata,s.rights,s.source_ref,s.ready,s.qc,s.expires_at,
        s.revoked_at AS license_revoked,s.size_bytes
    FROM workflow_jobs j JOIN deliveries d ON d.id=j.id JOIN accounts a ON a.id=j.account_id
    JOIN workspaces w ON w.id=j.workspace_id JOIN distribution_assets s ON s.id=d.asset_id
    LEFT JOIN provider_capacity p ON p.provider=a.provider LEFT JOIN oauth_grants g ON g.id=a.grant_id
    WHERE j.id=:j
"""


def detail(c, jid, lock=False):
    row = one(c, DETAIL + (" FOR UPDATE OF j,d" if lock else ""), j=jid)
    if not row:
        raise ValueError("Delivery unavailable")
    return row


def route(c, account, asset, due, cost=0):
    if due.utcoffset() is None or cost < 0:
        raise ValueError("Require offset-aware time and nonnegative cost")
    row = one(
        c,
        """SELECT a.id AS account_id,s.id AS asset_id,a.grant_id,a.grant_id AS current_grant,
        a.provider,a.external_id,a.rules,a.paused,a.state,a.timezone,a.rule_version,a.rule_version AS current_version,
        w.stopped OR EXISTS (SELECT FROM rehearsal_handoffs h WHERE h.workspace_id=w.id) AS stopped,
        coalesce(p.stopped,true) AS project_stopped,g.scopes,g.subject,g.revoked_at,g.vault IS NOT NULL AS has_secret,
        s.fingerprint,s.metadata,s.rights,s.source_ref,s.ready,s.qc,s.expires_at,s.revoked_at AS license_revoked
        FROM accounts a JOIN workspaces w ON w.id=a.workspace_id
        JOIN distribution_assets s ON s.workspace_id=a.workspace_id
        LEFT JOIN provider_capacity p ON p.provider=a.provider LEFT JOIN oauth_grants g ON g.id=a.grant_id
        WHERE a.id=:a AND s.id=:s""",
        a=account,
        s=asset,
    )
    if not row:
        raise ValueError("Account or asset unavailable")
    cost = max(cost, row["metadata"].get("cost_micros", 0))
    data = dict(row, due_at=due, cost_micros=cost, visibility="private")
    return data, reasons(data, clock(c)) + collisions(c, data)


def schedule(c, wid, account, asset, due, key, cost=0):
    # Serialize competing reservations in this workspace, never network calls.
    execute(c, "SELECT pg_advisory_xact_lock(hashtextextended(:w,7))", w=str(wid))
    prior = one(
        c,
        """SELECT j.id,j.due_at,d.asset_id,d.cost_micros,s.metadata FROM deliveries d
        JOIN distribution_assets s ON s.id=d.asset_id
        JOIN workflow_jobs j ON j.id=d.id WHERE d.account_id=:a AND d.occurrence_key=:key""",
        a=account,
        key=key,
    )
    if prior:
        cost = max(cost, prior["metadata"].get("cost_micros", 0))
        if (asset, due, cost) != (prior["asset_id"], prior["due_at"], prior["cost_micros"]):
            raise ValueError("Occurrence key conflicts with existing delivery")
        return prior["id"]
    row, issues = route(c, account, asset, due, cost)
    rules = Rules.model_validate(row["rules"])
    if issues:
        raise ValueError(", ".join(issues))
    auto = rules.mode == "policy"
    status = "scheduled" if auto else ("draft" if rules.mode == "manual" else "awaiting_approval")
    jid = enqueue(c, wid, "publish", asset, f"{account}:{key}", due, account, rules.priority, status)
    execute(
        c,
        """INSERT INTO deliveries(id,workspace_id,account_id,asset_id,occurrence_key,timezone,rule_version,
        grant_id,visibility,cost_micros,approval_hash,approval_until)
        VALUES(:j,:w,:a,:s,:key,:tz,:version,:g,'private',:cost,:digest,:expiry)""",
        j=jid,
        w=wid,
        a=account,
        s=asset,
        key=key,
        tz=row["timezone"],
        version=row["rule_version"],
        g=row["grant_id"],
        cost=row["cost_micros"],
        digest=approval(row) if auto else None,
        expiry=row["expires_at"] if auto else None,
    )
    return jid


def change(c, jid, action, actor=None, due=None):
    execute(
        c, """SELECT pg_advisory_xact_lock(hashtextextended(current_setting('clipper.workspace_id'),7))"""
    )
    row = detail(c, jid, True)
    state = row["status"]
    editable = {"draft", "awaiting_approval", "held", "scheduled", "retry_wait"}
    if action == "cancel" and state in editable | {"claimed", "transferring"}:
        uncertain = state == "transferring" or row["session_ref"] is not None
        return transition(
            c,
            jid,
            "unknown" if uncertain else "cancelled",
            "Cancellation requested during transfer" if uncertain else None,
        )
    if state not in editable or row["session_ref"]:
        raise ValueError("Review the existing attempt before changing this delivery")
    if action == "reschedule" and due and due.utcoffset() is not None:
        candidate = dict(row, due_at=due, timezone=row["current_timezone"])
        conflicts = collisions(c, candidate, jid)
        if conflicts:
            raise ValueError(", ".join(conflicts))
        execute(
            c,
            """UPDATE workflow_jobs SET due_at=:due,run_at=:due,updated_at=now(),
            status='awaiting_approval',reason=NULL WHERE id=:j""",
            due=due,
            j=jid,
        )
        execute(
            c,
            "UPDATE deliveries SET approval_hash=NULL,approval_until=NULL,approved_by=NULL WHERE id=:j",
            j=jid,
        )
    elif action == "approve" and actor:
        now = clock(c)
        row = dict(
            row,
            grant_id=row["current_grant"],
            rule_version=row["current_version"],
            timezone=row["current_timezone"],
        )
        rule = Rules.model_validate(row["rules"])
        issues = reasons(row, now) + collisions(c, row, jid)
        if now > row["due_at"] + timedelta(minutes=rule.grace_minutes):
            issues.append("Choose a new time")
        if issues:
            raise ValueError(", ".join(issues))
        execute(
            c,
            """UPDATE deliveries SET approval_hash=:hash,approved_by=:actor,approval_until=:expiry,
            grant_id=:g,rule_version=:v,timezone=:tz,updated_at=now() WHERE id=:j""",
            g=row["grant_id"],
            v=row["rule_version"],
            tz=row["timezone"],
            hash=approval(row),
            actor=actor,
            j=jid,
            expiry=min(row["expires_at"], max(now, row["due_at"]) + timedelta(hours=12)),
        )
        transition(c, jid, "scheduled")
    else:
        raise ValueError("Invalid delivery action")


def transition(c, jid, state, reason=None, delay=0):
    execute(
        c,
        """UPDATE workflow_jobs SET status=:state,reason=:reason,lease_until=NULL,
        updated_at=clock_timestamp(),run_at=greatest(due_at,clock_timestamp()+make_interval(secs=>:delay)),
        progress=CASE WHEN :state IN ('confirmed','published','completed') THEN 100 ELSE progress END
        WHERE id=:j""",
        state=state,
        reason=reason,
        delay=delay,
        j=jid,
    )


def recover(c, kind):
    return execute(
        c,
        """UPDATE workflow_jobs SET status=CASE WHEN status IN ('transferring','processing')
        THEN 'unknown' WHEN attempt>=6 THEN 'dead_letter' ELSE 'retry_wait' END,
        reason='Worker lease expired',lease_until=NULL,updated_at=clock_timestamp(),fence=fence+1
        WHERE kind=:kind AND lease_until<=clock_timestamp() AND status IN ('claimed','transferring','processing')""",
        kind=kind,
    ).rowcount


def claim(c, kind):
    recover(c, kind)
    if kind == "publish":
        row = one(
            c,
            """SELECT j.id,a.provider FROM workflow_jobs j JOIN accounts a ON a.id=j.account_id
            JOIN workspaces w ON w.id=j.workspace_id JOIN provider_capacity p ON p.provider=a.provider
            WHERE j.kind='publish' AND j.status IN ('scheduled','retry_wait')
              AND j.run_at<=now() AND j.due_at<=now() AND NOT a.paused AND NOT w.stopped AND NOT p.stopped
              AND (a.blocked_until IS NULL OR a.blocked_until<=now()) AND (p.used<p.ceiling OR p.reset_at<=now())
              AND NOT EXISTS (SELECT FROM workflow_jobs b WHERE b.account_id=a.id AND b.kind='publish'
                  AND b.status IN ('claimed','transferring','processing'))
            ORDER BY a.last_claim NULLS FIRST,j.due_at,j.priority DESC,j.id
            LIMIT 1 FOR UPDATE OF a,j SKIP LOCKED""",
        )
        if not row:
            return None
        if not execute(
            c,
            """UPDATE provider_capacity SET used=CASE WHEN reset_at<=now() THEN 1 ELSE used+1 END,
            reset_at=CASE WHEN reset_at<=now() THEN now()+interval '24 hours' ELSE reset_at END
            WHERE provider=:p AND NOT stopped AND (used<ceiling OR reset_at<=now())""",
            p=row["provider"],
        ).rowcount:
            return None
        execute(
            c,
            "UPDATE accounts SET last_claim=clock_timestamp() WHERE id=(SELECT account_id FROM workflow_jobs WHERE id=:j)",
            j=row["id"],
        )
    else:
        row = one(
            c,
            """SELECT j.id FROM workflow_jobs j WHERE j.kind=:k
            AND j.status IN ('scheduled','retry_wait') AND j.run_at<=now() AND j.due_at<=now()
            AND NOT EXISTS (SELECT FROM dependencies d JOIN workflow_jobs p ON p.id=d.parent_id
                WHERE d.job_id=j.id AND p.status NOT IN ('completed','published','confirmed'))
            ORDER BY j.priority DESC,j.due_at LIMIT 1 FOR UPDATE OF j SKIP LOCKED""",
            k=kind,
        )
        if not row:
            return None
    return one(
        c,
        """UPDATE workflow_jobs SET status='claimed',attempt=attempt+1,reason=NULL,
        lease_until=clock_timestamp()+interval '90 seconds',fence=fence+1,updated_at=clock_timestamp()
        WHERE id=:j RETURNING *""",
        j=row["id"],
    )


class LostLease(Exception):
    pass


def valid(c, job):
    row = one(
        c,
        """SELECT * FROM workflow_jobs WHERE id=:j AND fence=:f AND lease_until>clock_timestamp()
        AND status IN ('claimed','transferring','processing') FOR UPDATE""",
        j=job["id"],
        f=job["fence"],
    )
    if not row:
        raise LostLease()
    return row


def heartbeat(c, job, progress=None):
    valid(c, job)
    execute(
        c,
        """UPDATE workflow_jobs SET lease_until=clock_timestamp()+interval '90 seconds',
        progress=coalesce(:progress,progress),updated_at=clock_timestamp() WHERE id=:j""",
        j=job["id"],
        progress=progress,
    )


def retry(c, job, reason, after=0):
    valid(c, job)
    if job["attempt"] >= 6:
        return transition(c, job["id"], "dead_letter", reason)
    wait = max(after, (15, 60, 300, 1200, 3600)[job["attempt"] - 1] * random.uniform(1, 1.2))
    if job["kind"] == "publish":
        execute(
            c,
            """UPDATE accounts SET blocked_until=clock_timestamp()+make_interval(secs=>:wait),
                error_code=:msg WHERE id=:a""",
            wait=wait,
            msg=reason,
            a=job["account_id"],
        )
    transition(c, job["id"], "retry_wait", reason, wait)
