"""Bounded outbox dispatch and account-scoped statistics workers."""

import argparse
import os
from threading import Event
from uuid import UUID

from psycopg.types.json import Jsonb
from sqlalchemy import create_engine

from backend.tenant.database import workspace_transaction
from .grants import API, Google, Vault, Unavailable
from .ledger import execute, one, valid
from .workers import Worker, SafeRetry


def dispatch(engine, workspace, publish, limit=50):
    """The transport receives IDs only. A crash before acknowledgement permits redelivery."""
    with workspace_transaction(engine, workspace) as c:
        batch = (
            execute(
                c,
                """WITH due AS (
          SELECT id FROM workflow_outbox WHERE sent_at IS NULL AND
          (claim_until IS NULL OR claim_until<now()) ORDER BY created_at,id
          LIMIT :n FOR UPDATE SKIP LOCKED)
          UPDATE workflow_outbox o SET claim_id=gen_random_uuid(),claim_until=now()+interval '90 seconds'
          FROM due WHERE o.id=due.id RETURNING o.*""",
                n=max(1, min(100, limit)),
            )
            .mappings()
            .all()
        )
    for row in batch:
        publish(row["kind"], {key: str(row[key]) for key in ("workspace_id", "job_id", "event_id")})
        with workspace_transaction(engine, workspace) as c:
            execute(
                c,
                "UPDATE workflow_outbox SET sent_at=now() WHERE id=:id AND claim_id=:token",
                id=row["id"],
                token=row["claim_id"],
            )
    return len(batch)


def sync_handler(worker):
    def sync(job, report):
        with worker.tx() as c:
            valid(c, job)
            destination = one(
                c,
                """SELECT a.grant_id,a.external_id FROM accounts a JOIN oauth_grants g ON g.id=a.grant_id AND g.subject=a.external_id JOIN workspaces w
                ON a.workspace_id=w.id WHERE a.id=:a AND a.provider='youtube' AND a.state='connected'
                AND NOT w.stopped AND NOT a.paused AND NOT EXISTS (SELECT FROM rehearsal_handoffs)""",
                a=job["account_id"],
            )
            if not destination:
                raise Unavailable()
            ids = [
                r[0]
                for r in execute(
                    c,
                    """SELECT d.remote_id FROM deliveries d JOIN workflow_jobs j
                ON d.id=j.id WHERE j.status IN ('published','confirmed') AND d.account_id=:a AND
                (:all_posts OR d.id=:target) AND d.remote_id IS NOT NULL""",
                    a=job["account_id"],
                    all_posts=job["target"] == job["account_id"],
                    target=job["target"],
                )
            ]
        if not ids:
            raise Unavailable("No confirmed posts")
        token = worker.credentials.refresh(worker.engine, worker.workspace, destination["grant_id"])
        for start in range(0, len(ids), 50):
            report(start * 100 // len(ids))
            page = ids[start : start + 50]
            res = worker.credentials.request(
                "GET",
                API + "videos",
                headers={"Authorization": "Bearer " + token},
                params={"id": ",".join(page), "part": "snippet,statistics"},
            )
            if res.status_code == 429:
                raise SafeRetry(int(res.headers.get("Retry-After", "60")))
            if res.status_code != 200:
                raise Unavailable()
            items = {i["id"]: i for i in res.json()["items"]}
            if set(items) != set(page):
                raise Unavailable()
            with worker.tx() as c:
                valid(c, job)
                if not one(
                    c,
                    """SELECT id FROM accounts WHERE id=:a AND grant_id=:g AND NOT paused
                                AND state='connected' FOR UPDATE""",
                    a=job["account_id"],
                    g=destination["grant_id"],
                ):
                    raise Unavailable()
                for remote, item in items.items():
                    if item["snippet"]["channelId"] != destination["external_id"]:
                        raise Unavailable()
                    metrics = {
                        key: int(item["statistics"][key])
                        for key in ("viewCount", "likeCount", "commentCount")
                        if key in item["statistics"]
                    }
                    execute(
                        c,
                        """INSERT INTO account_samples(workspace_id,account_id,remote_id,counters,observed_at)
                        VALUES(:w,:a,:r,:data,clock_timestamp())""",
                        w=worker.workspace,
                        a=job["account_id"],
                        r=remote,
                        data=Jsonb(metrics),
                    )
                if start + len(page) == len(ids):
                    execute(c, "UPDATE accounts SET last_sync=now() WHERE id=:a", a=job["account_id"])

    return sync


def main():
    parser = argparse.ArgumentParser(description="Account-specific YouTube reads only")
    parser.add_argument("--workspace", type=UUID, required=True)
    parser.add_argument("--slots", type=int, default=2)
    args = parser.parse_args()
    engine = create_engine(os.environ["CLIPPER_SYNC_DSN"], hide_parameters=True, pool_pre_ping=True)
    google = Google(
        os.environ["CLIPPER_ORIGIN"],
        os.environ["CLIPPER_GOOGLE_CLIENT_ID"],
        os.environ["CLIPPER_GOOGLE_CLIENT_SECRET"],
        Vault(os.environ["CLIPPER_VAULT_KEY"]),
    )
    worker = Worker(engine, args.workspace, google, None)
    stop = Event()
    import signal

    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        worker.serve(stop, "sync", args.slots, sync_handler(worker))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
