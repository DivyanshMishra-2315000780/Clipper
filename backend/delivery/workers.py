"""Leased workers. No transaction spans transfer, refresh, polling or backoff."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from threading import Event, Thread

from backend.tenant.database import workspace_transaction
from .grants import Busy, Unavailable, revoke_local
from .ledger import (
    claim,
    clock,
    collisions,
    detail,
    enqueue,
    execute,
    heartbeat,
    LostLease,
    one,
    reasons,
    retry,
    transition,
    valid,
)


class SafeRetry(Exception):
    """Provider explicitly rejected the request before acceptance."""

    def __init__(self, seconds=0):
        self.seconds = seconds


class Unauthorized(Exception):
    pass


class Worker:
    def __init__(self, engine, workspace, credentials, provider):
        self.engine, self.workspace = engine, workspace
        self.credentials, self.provider = credentials, provider

    def tx(self):
        return workspace_transaction(self.engine, self.workspace)

    def take(self, kind="publish"):
        with self.tx() as c:
            return claim(c, kind)

    @contextmanager
    def renew(self, job):
        stop = Event()

        def beat():
            while not stop.wait(20):
                try:
                    with self.tx() as c:
                        heartbeat(c, job)
                except Exception:
                    # A failed heartbeat cannot authorize a write. All writes recheck the lease.
                    return

        thread = Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=2)

    def check(self, job, *, start=False, checkpoint=None):
        with self.tx() as c:
            active = valid(c, job)
            row = detail(c, job["id"])
            issues = reasons(row, clock(c), True) + collisions(c, row, job["id"])
            if issues:
                transition(c, job["id"], "held" if active["status"] == "claimed" else "unknown", issues[0])
                return None
            if start:
                execute(
                    c,
                    "UPDATE workflow_jobs SET status='transferring',updated_at=now() WHERE id=:j",
                    j=job["id"],
                )
            if checkpoint:
                session, offset = checkpoint
                if not 0 <= offset <= row["size_bytes"]:
                    raise ValueError("Invalid provider offset")
                sealed = self.credentials.vault.seal(job["id"], session)
                execute(
                    c,
                    "UPDATE deliveries SET session_ref=:s,committed_bytes=:offset,updated_at=now() WHERE id=:j",
                    s=sealed,
                    offset=offset,
                    j=job["id"],
                )
                heartbeat(c, job, min(99, int(100 * offset / row["size_bytes"])))
            return row

    def record(self, job, remote):
        with self.tx() as c:
            valid(c, job)
            if not remote or not isinstance(remote, str):
                raise ValueError("No canonical provider ID")
            execute(
                c,
                """UPDATE deliveries SET remote_id=:rid,committed_bytes=(SELECT size_bytes
                 FROM distribution_assets WHERE id=asset_id),updated_at=now() WHERE id=:j""",
                rid=remote,
                j=job["id"],
            )
            execute(
                c,
                "UPDATE workflow_jobs SET status='processing',progress=99,updated_at=now() WHERE id=:j",
                j=job["id"],
            )

    def finish(self, job, remote, result):
        with self.tx() as c:
            valid(c, job)
            row = detail(c, job["id"])
            if (
                result.get("channel") != row["external_id"]
                or result.get("id") != remote
                or result.get("privacy") not in {"private", "public", "unlisted"}
            ):
                return transition(c, job["id"], "unknown", "Verify remote identity and privacy")
            privacy = result["privacy"]
            execute(
                c,
                """UPDATE deliveries SET actual_visibility=:privacy,receipt=jsonb_build_object(
                'remote_id',CAST(:rid AS text),'observed_at',clock_timestamp(),'processed',CAST(:done AS boolean)),
                updated_at=now() WHERE id=:j""",
                privacy=privacy,
                rid=remote,
                done=result.get("processed") is True,
                j=job["id"],
            )
            issues = reasons(row, clock(c), True)
            if issues or privacy != row["visibility"]:
                return transition(c, job["id"], "unknown", "Remote action needs reconciliation")
            if result.get("failed"):
                return transition(c, job["id"], "failed", "Remote processing failed")
            if result.get("processed") is not True:
                return transition(c, job["id"], "unknown", "Remote processing not yet verified")
            transition(c, job["id"], "published" if privacy == "public" else "confirmed")
            execute(c, "UPDATE accounts SET error_code=NULL WHERE id=:a", a=job["account_id"])
            for minutes in (15, 60, 360, 1440, 4320, 10080):
                enqueue(
                    c,
                    self.workspace,
                    "sync",
                    job["id"],
                    f"{job['id']}:{minutes}",
                    clock(c) + timedelta(minutes=minutes),
                    job["account_id"],
                )

    def send(self, job):
        jid = job["id"]
        row = self.check(job)
        if not row:
            return
        if not row["grant_id"]:
            raise Unavailable()
        for force in (False, True):
            try:
                token = self.credentials.refresh(self.engine, self.workspace, row["grant_id"], force=force)
                row = self.check(job, start=True)
                if not row:
                    return

                def save(session, offset):
                    if not self.check(job, checkpoint=(session, offset)):
                        raise LostLease()

                link = self.credentials.vault.open(jid, row["session_ref"]) if row["session_ref"] else None
                remote = self.provider.upload(row, token, link, save)
                break
            except Unauthorized:
                if force:
                    with self.tx() as c:
                        valid(c, job)
                        revoke_local(c, row["grant_id"])
                    raise Unavailable()
        self.record(job, remote)
        self.finish(job, remote, self.provider.status(row, token, remote))

    def reconcile(self, jid):
        """Read provider state only. An inconclusive probe never starts a new upload."""
        with self.tx() as c:
            row = detail(c, jid, True)
            if row["status"] != "unknown" or row["grant_id"] != row["current_grant"]:
                raise ValueError("Reconciliation requires the original grant and an unknown outcome")
            job = one(
                c,
                """UPDATE workflow_jobs SET fence=fence+1,lease_until=now()+interval '90 seconds',
                status='processing' WHERE id=:j RETURNING *""",
                j=jid,
            )
        try:
            token = self.credentials.refresh(self.engine, self.workspace, row["grant_id"])
            link = self.credentials.vault.open(jid, row["session_ref"]) if row["session_ref"] else None
            remote = row["remote_id"] or self.provider.lookup(row, token, link)
            if not remote:
                raise Unavailable()
            self.record(job, remote)
            self.finish(job, remote, self.provider.status(row, token, remote))
        except Exception:
            self.uncertain(job)

    def uncertain(self, job):
        with self.tx() as c:
            valid(c, job)
            transition(c, job["id"], "unknown", "Check remote outcome before any retry")

    def execute_job(self, job, handler=None):
        with self.renew(job):
            try:
                if job["kind"] == "publish":
                    self.send(job)
                else:
                    if not handler:
                        raise Unavailable()

                    def report(value):
                        with self.tx() as c:
                            heartbeat(c, job, value)

                    report(0)
                    handler(job, report)
                    with self.tx() as c:
                        valid(c, job)
                        transition(c, job["id"], "completed")
            except LostLease:
                return
            except Exception as exc:
                with self.tx() as c:
                    current = valid(c, job)
                    if current["status"] == "processing":
                        transition(c, job["id"], "unknown", "Check remote processing")
                    elif (
                        isinstance(exc, SafeRetry) or isinstance(exc, Busy) and current["status"] == "claimed"
                    ):
                        retry(c, job, "Provider backoff", getattr(exc, "seconds", 0))
                    elif isinstance(exc, Unavailable):
                        transition(c, job["id"], "held", "Reconnect or review permissions")
                    elif current["status"] == "transferring":
                        transition(c, job["id"], "unknown", "Check remote outcome before any retry")
                    else:
                        retry(c, job, "Worker error")

    def once(self, kind="publish", handler=None):
        job = self.take(kind)
        if job:
            self.execute_job(job, handler)
            return job["id"]

    def serve(self, stop, kind="publish", slots=3, handler=None):
        if not 1 <= slots <= 32 or (kind != "publish" and not handler):
            raise ValueError("Choose bounded concurrency and a configured handler")

        def loop():
            while not stop.is_set():
                try:
                    if self.once(kind, handler) is None:
                        stop.wait(0.5)
                except Exception:
                    stop.wait(2)

        with ThreadPoolExecutor(max_workers=slots) as pool:
            list(pool.map(lambda _: loop(), range(slots)))
