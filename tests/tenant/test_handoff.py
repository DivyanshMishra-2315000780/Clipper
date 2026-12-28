"""Exercise both real database engines without a live library or delivery adapter."""
from contextlib import closing
import os
import sqlite3
from uuid import uuid4

import pytest

if not os.getenv("CLIPPER_TEST_PG_BIN"):
    pytest.skip("Enable disposable PostgreSQL to run the handoff drill", allow_module_level=True)

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from backend.database import SCHEMA_SQL
from backend.tenant.database import workspace_transaction
from backend.tenant.handoff import frozen_replica, probe_writer, release_replica, restore_drill, start_drill, suspend_drill
from backend.tenant.inventory import inspect_inventory, snapshot_digest
from backend.tenant.snapshot import verify_library


@pytest.mark.parametrize("outcome", ["published", "publishing", "failed"])
def test_handoff_and_recovery_hold(runtime, tmp_path, outcome):
    wid = uuid4()
    with workspace_transaction(runtime, wid) as conn:
        conn.execute(text("INSERT INTO workspaces(id, name) VALUES (:w,'drill')"), {"w": wid})
    frozen = tmp_path / "private"
    (frozen / "originals").mkdir(parents=True)
    media = frozen / "originals" / "sample.mp4"
    media.write_bytes(b"isolated fixture")
    source = frozen / "test.db"
    stage = tmp_path / "stage"
    candidate = tmp_path / "delta"
    stamp = "2026-12-28T05:30:00+05:30"
    with closing(sqlite3.connect(source)) as db, db:
        db.executescript(SCHEMA_SQL)
        db.execute("""INSERT INTO videos(id,title,filename,file_path,created_at,updated_at)
                      VALUES ('v','fixture','sample.mp4','sample.mp4',?,?)""", (stamp, stamp))
        db.execute("""INSERT INTO publish_queue(id,platform,content_hash,title,media_path,status,
                      platform_post_id,created_at) VALUES ('p','youtube','a','title','sample.mp4',?,'007',?)""",
                   (outcome, stamp))
        db.execute("""INSERT INTO analytics_metrics(id,platform,content_id,recorded_at)
                      VALUES ('metric','youtube','private-value',?)""", (stamp,))
    original = source.read_bytes()
    report = verify_library(runtime, wid, source, frozen, stage, "UTC")

    inventory = inspect_inventory(source, report)
    assert inventory["excluded_counts"]["analytics_metrics"] == 1
    assert inventory["source_counts"]["publish_queue"] == 1
    assert "private-value" not in str(inventory)
    from backend.tenant.inventory import review_exclusions
    review = dict(workspace=str(wid), snapshot_sha256=report["snapshot_sha256"], tables={})
    with pytest.raises(ValueError, match="every"):
        review_exclusions(source, report, review)
    review["tables"] = {name: dict(count=count, action="retain_offline", reviewer="fixture", policy_ref="test")
                        for name, count in inventory["excluded_counts"].items() if count}
    assert review_exclusions(source, report, review)["transfer_authorized"] is False
    review["tables"]["analytics_metrics"]["count"] = 2
    with pytest.raises(ValueError, match="analytics_metrics"):
        review_exclusions(source, report, review)
    with pytest.raises(ValueError, match="freeze"):
        review_exclusions(source, report, dict(review, workspace=str(uuid4())))
    unknown = tmp_path / "unexpected.db"
    unknown.write_bytes(original)
    with closing(sqlite3.connect(unknown)) as db, db:
        db.execute("CREATE TABLE unmapped (id INTEGER)")
    with pytest.raises(ValueError, match="schema"):
        inspect_inventory(unknown, dict(report, snapshot_sha256=snapshot_digest(unknown)))

    def state():
        with workspace_transaction(runtime, wid) as conn:
            return conn.execute(text("SELECT phase,delivery_suspended FROM rehearsal_handoffs")).one_or_none()

    scratch = tmp_path / "scratch.db"
    with frozen_replica(source, scratch) as replica:
        with closing(sqlite3.connect(scratch, timeout=0)) as second, pytest.raises(sqlite3.OperationalError, match="locked"):
            second.execute("BEGIN IMMEDIATE")
        media.write_bytes(b"changed")
        with pytest.raises(ValueError, match="changed inputs"):
            start_drill(runtime, wid, stage, replica, frozen, candidate)
        assert state() is None
        media.write_bytes(b"isolated fixture")
        epoch = start_drill(runtime, wid, stage, replica, frozen, candidate)
        assert state() == ("postgres", True)
        from backend.delivery.grants import require_active_workspace, Unavailable
        with workspace_transaction(runtime, wid) as conn, pytest.raises(Unavailable):
            require_active_workspace(conn, wid)
        with pytest.raises(ValueError, match="already started"):
            start_drill(runtime, wid, stage, replica, frozen, candidate)
        probe_writer(runtime, wid, epoch)
        with pytest.raises(DBAPIError) as error:
            probe_writer(runtime, wid, uuid4())
        assert error.value.orig.sqlstate == "55000"
        with pytest.raises(ValueError, match="Suspend"):
            restore_drill(runtime, wid, stage, {})
        suspend_drill(runtime, wid)
        assert state() == ("reconciling", True)
        with pytest.raises(DBAPIError):
            probe_writer(runtime, wid, epoch)
        with pytest.raises(ValueError, match="Rollback"):
            release_replica(runtime, wid, stage, replica)
        evidence = {"p": ("youtube", "007")}
        if outcome == "published":
            for bad in ({}, {"p": ("youtube", "7")}, {"p": ("other", "007")}):
                with pytest.raises(ValueError, match="external evidence"):
                    restore_drill(runtime, wid, stage, bad)
                assert state() == ("reconciling", True)
            restore_drill(runtime, wid, stage, evidence)
            assert state() == ("restored", True)
            release_replica(runtime, wid, stage, replica)
            with pytest.raises(DBAPIError):
                probe_writer(runtime, wid, epoch)
        else:
            with pytest.raises(ValueError, match="Unknown external outcome"):
                restore_drill(runtime, wid, stage, evidence)
            assert state() == ("reconciling", True)
    assert source.read_bytes() == original
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 0
        assert conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts")) == report["manifest_key"].split("/")[1]
    with closing(sqlite3.connect(scratch, timeout=0)) as db:
        if outcome == "published":
            db.execute("UPDATE videos SET title='resumed'")
            db.rollback()
        else:
            with pytest.raises(sqlite3.IntegrityError, match="Replica frozen"):
                db.execute("UPDATE videos SET title='unexpected'")
