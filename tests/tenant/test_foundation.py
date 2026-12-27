from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from backend.tenant.database import migrate, workspace_transaction


@pytest.fixture(scope="module")
def runtime(postgres):
    from sqlalchemy import event

    with postgres.begin() as conn:
        migrate(conn)
        migrate(conn)
        conn.exec_driver_sql("CREATE ROLE clipper_test_runtime NOLOGIN NOSUPERUSER NOBYPASSRLS")
        conn.exec_driver_sql("GRANT SELECT, INSERT ON workspaces, memberships, accounts, "
                             "legacy_sources, legacy_publications TO clipper_test_runtime")
    restricted = create_engine(postgres.url, pool_size=1, max_overflow=0, hide_parameters=True)

    @event.listens_for(restricted, "connect")
    def use_restricted_role(dbapi, _):
        dbapi.execute("SET ROLE clipper_test_runtime")
        dbapi.commit()

    try:
        yield restricted
    finally:
        restricted.dispose()


def workspace(engine):
    wid = uuid4()
    with workspace_transaction(engine, wid) as conn:
        conn.execute(text("INSERT INTO workspaces(id, name) VALUES (:id, 'test')"), {"id": wid})
    return wid


def test_isolation_and_account_identity(runtime, postgres):
    a, b = workspace(runtime), workspace(runtime)
    with pytest.raises(PermissionError), workspace_transaction(postgres, a):
        pass
    insert = text("""INSERT INTO accounts(workspace_id, provider, external_id, label, timezone)
                     VALUES (:wid, 'youtube', :external, 'test', 'Asia/Kolkata') RETURNING id""")
    with workspace_transaction(runtime, a) as conn:
        ids = [conn.scalar(insert, {"wid": a, "external": name}) for name in ("A", "B", "C")]
        assert len(set(ids)) == 3
        assert conn.scalar(text("SELECT count(*) FROM accounts WHERE paused AND state = 'reconnect_required'")) == 3
    with runtime.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 0
    with pytest.raises(IntegrityError), workspace_transaction(runtime, a) as conn:
        conn.execute(insert, {"wid": a, "external": "A"})
    with workspace_transaction(runtime, b) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 0
        conn.execute(insert, {"wid": b, "external": "A"})
    with pytest.raises(DBAPIError) as err, workspace_transaction(runtime, b) as conn:
        conn.execute(insert, {"wid": a, "external": "D"})
    assert err.value.orig.sqlstate == "42501"
    with pytest.raises(IntegrityError) as err, workspace_transaction(runtime, b) as conn:
        conn.execute(text("""INSERT INTO legacy_publications
            (workspace_id, legacy_id, provider, account_id, historical_status)
            VALUES (:wid,'post','youtube',:account,'scheduled')"""), {"wid": b, "account": ids[0]})
    assert err.value.orig.sqlstate == "23503"


def test_frozen_snapshot_replay_and_recovery(runtime, tmp_path):
    import hashlib
    import sqlite3
    from contextlib import closing
    from datetime import datetime, timezone

    from backend.database import SCHEMA_SQL
    from backend.tenant.snapshot import rehearse_import

    snapshot = tmp_path / "frozen.db"
    originals = tmp_path / "originals"
    originals.mkdir()
    media = originals / "sample.mp4"
    media.write_bytes(b"synthetic checksum fixture")
    stamp = "2026-12-28T05:30:00+05:30"
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.executescript(SCHEMA_SQL)
        db.executemany("INSERT INTO social_accounts (id,platform,account_id,updated_at) VALUES (?,?,?,?)",
                       [("slot1", "youtube", "channelA", stamp), ("slot2", "instagram", "", stamp)])
        db.executemany("""INSERT INTO videos(id,title,filename,file_path,created_at,updated_at)
            VALUES (?, 'fixture', 'original', ?, ?, ?)""",
                       [("v1", "Z:/legacy/sample.mp4", stamp, stamp), ("v2", "missing.mp4", stamp, stamp)])
        db.execute("""INSERT INTO clips(id,video_id,cycle_id,clip_index,title,start_time,end_time,duration,
                   created_at,updated_at) VALUES ('c','v1','cycle',1,'clip',0,30,30,?,?)""", (stamp, stamp))
        db.execute("""INSERT INTO publish_queue(id,clip_id,platform,account_id,content_hash,title,media_path,
                   status,scheduled_for,platform_post_id,created_at)
                   VALUES ('p','c','youtube','slot1','x','test','x','scheduled',?,'000123',?)""", (stamp, stamp))
    before = snapshot.read_bytes()
    wid = workspace(runtime)

    def run():
        return rehearse_import(runtime, wid, snapshot, originals, "Asia/Kolkata")

    first = run()
    assert run() == first
    assert first["missing_originals"] == ["v2"]
    assert first["skipped_slots"] == ["slot2"]
    assert first["unassigned_history"] == ["p"]
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts WHERE paused AND state='reconnect_required'")) == 1
        row = conn.execute(text("""SELECT p.remote_id, p.account_id, p.due_at, s.sha256 FROM legacy_publications p
            JOIN legacy_sources s ON (p.workspace_id,p.source_id)=(s.workspace_id,s.id)""")).one()
        assert row.account_id is None and row.remote_id == "000123"
        assert row.due_at == datetime(2026, 12, 28, tzinfo=timezone.utc)
        assert row.sha256 == hashlib.sha256(media.read_bytes()).hexdigest()
    media.write_bytes(b"changed")
    with pytest.raises(ValueError, match="drift"):
        run()
    media.write_bytes(b"synthetic checksum fixture")
    assert run() == first
    assert snapshot.read_bytes() == before
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.execute("UPDATE publish_queue SET scheduled_for='2026-12-28T05:30:00'")
    with pytest.raises(ValueError, match="Ambiguous timestamp"):
        run()
