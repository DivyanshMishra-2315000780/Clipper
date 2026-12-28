import os
from uuid import uuid4

import pytest

if not os.getenv("CLIPPER_TEST_PG_BIN"):
    pytest.skip("Set CLIPPER_TEST_PG_BIN and install requirements-tenant.txt", allow_module_level=True)


from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from backend.tenant.database import workspace_transaction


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


def test_authenticated_accounts_api(runtime, postgres, reader):
    from http.cookies import SimpleCookie

    from fastapi import Response
    from fastapi.testclient import TestClient

    from backend.tenant.api import create_app
    from backend.tenant.sessions import COOKIE, issue_verified_session, revoke_session

    wid, other = workspace(runtime), workspace(runtime)
    with postgres.begin() as conn:
        uid = conn.scalar(text("INSERT INTO users(issuer, subject) VALUES ('fixture','member') RETURNING id"))
        conn.execute(text("INSERT INTO memberships(workspace_id,user_id,role) VALUES (:w,:u,'owner')"),
                     {"w": wid, "u": uid})
        for w, name in [(wid, "A"), (wid, "B"), (wid, "C"), (other, "private")]:
            conn.execute(text("SELECT set_config('clipper.workspace_id', :w, true)"), {"w": str(w)})
            conn.execute(text("""INSERT INTO accounts(workspace_id,provider,external_id,label,timezone)
                               VALUES (:w,'youtube',:name,:name,'UTC')"""), {"w": w, "name": name})

    def session(mfa, subject="member"):
        response = Response()
        with postgres.begin() as conn:
            conn.exec_driver_sql("SET LOCAL ROLE clipper_test_identity")
            conn.execute(text("SELECT set_config('clipper.workspace_id', :w, true)"), {"w": str(wid)})
            issue_verified_session(conn, response, issuer="fixture", subject=subject, mfa=mfa, workspace_id=wid)
        cookie = SimpleCookie(response.headers["set-cookie"])[COOKIE]
        assert cookie["secure"] and cookie["httponly"] and cookie["path"] == "/" and not cookie["domain"]
        return cookie.value

    with pytest.raises(PermissionError):
        session(True, "unknown")
    url = f"/api/v1/workspaces/{wid}/accounts"
    report = f"/api/v1/workspaces/{wid}/rehearsal"
    with pytest.raises(DBAPIError) as error, workspace_transaction(reader, wid) as conn:
        conn.execute(text("SELECT manifest_sha256 FROM rehearsal_receipts"))
    assert error.value.orig.sqlstate == "42501"
    with TestClient(create_app(reader), base_url="https://testserver") as client:
        assert client.get(url, headers={"X-User-ID": str(uid)}).status_code == 401
        assert client.get(report).status_code == 401
        client.cookies.set(COOKIE, session(False))
        assert client.get(report).status_code == 403
        assert client.get(url).status_code == 403
        expired = session(True)
        with postgres.begin() as conn:
            conn.exec_driver_sql("UPDATE login_sessions SET created_at=now()-interval '2 hours', "
                                 "expires_at=now()-interval '1 hour'")
        client.cookies.set(COOKIE, expired)
        assert client.get(url).status_code == 401
        token = session(True)
        client.cookies.set(COOKIE, token)
        assert client.get(report).json() is None
        assert client.get(f"/api/v1/workspaces/{other}/rehearsal").status_code == 404
        page = client.get(url, params={"limit": 2})
        assert page.status_code == 200, page.text
        assert "no-store" in page.headers["cache-control"]
        assert "token" not in page.text and "legacy_id" not in page.text
        first = page.json()
        second = client.get(url, params={"limit": 2, "cursor": first["next_cursor"]}).json()
        assert second["next_cursor"] is None
        assert {r["label"] for r in first["items"] + second["items"]} == {"A", "B", "C"}
        assert client.get(f"/api/v1/workspaces/{other}/accounts").status_code == 404
        assert client.get("/api/settings").status_code == 404
        for role in ("administrator", "publisher", "editor", "analyst", "billing"):
            with postgres.begin() as conn:
                conn.execute(text("UPDATE memberships SET role=:role WHERE user_id=:uid"), {"role": role, "uid": uid})
            assert client.get(url).status_code == (403 if role == "billing" else 200)
            assert client.get(report).status_code == (200 if role == "administrator" else 403)
        with postgres.begin() as conn:
            conn.exec_driver_sql("SET LOCAL ROLE clipper_test_identity")
            revoke_session(conn, token)
        assert client.get(url).status_code == 401
    with runtime.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM login_sessions")) == 0


def test_frozen_library_replay_and_damage(runtime, tmp_path):
    import hashlib
    import json
    import sqlite3
    from contextlib import closing

    from backend.database import SCHEMA_SQL, _apply_migrations
    from backend.tenant.archive import check_archive
    from backend.tenant.snapshot import rehearse_library, verify_library
    from backend.utils.ffmpeg_helper import run_ffmpeg

    frozen = tmp_path / "frozen"
    stage = tmp_path / "stage"
    for folder in ("originals", "clips", "longform", "exports", "subtitles"):
        (frozen / folder).mkdir(parents=True)
    original = frozen / "originals" / "sample.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "color=c=blue:s=320x240:r=5:d=1", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(original)])
    video = original.read_bytes()
    for folder in ("clips", "longform", "exports"):
        (frozen / folder / "sample.mp4").write_bytes(video)
    (tmp_path / "outside.jpg").write_bytes(b"never import")
    (frozen / "subtitles" / "sub.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nCaption\n")
    stamp = "2026-12-28T05:30:00+05:30"
    snapshot = frozen / "snapshot.db"
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA_SQL)
        _apply_migrations(db)
        db.execute("""INSERT INTO social_accounts(id,platform,account_id,encrypted_access_token,updated_at)
                      VALUES ('slot','youtube','A','never import',?)""", (stamp,))
        db.execute("""INSERT INTO videos(id,title,filename,file_path,created_at,updated_at,rights_verified)
                      VALUES ('v','sample','sample.mp4','Z:/data/sample.mp4',?,?,1)""", (stamp, stamp))
        db.execute("""INSERT INTO transcripts(id,video_id,full_text,created_at) VALUES ('t','v','Caption',?)""",
                   (stamp,))
        db.execute("""INSERT INTO clips(id,video_id,cycle_id,clip_index,title,start_time,end_time,duration,
                      edited_clip_path,subtitle_srt_path,subtitle_cues_json,thumbnail_path,status,created_at,updated_at)
                      VALUES ('1','v','cycle',1,'short',0,1,1,'sample.mp4','sub.srt','[{"text":"edited"}]',
                              ?,'ready',?,?)""", (str(tmp_path / "outside.jpg"), stamp, stamp))
        db.execute("""INSERT INTO longform_projects(id,video_id,title,chapters_json,output_path,export_path,
                      status,created_at,updated_at) VALUES ('1','v','long','[{"title":"start"}]','sample.mp4',
                      'sample.mp4','ready',?,?)""", (stamp, stamp))
        db.executemany("""INSERT INTO publish_queue(id,clip_id,longform_id,platform,account_id,content_hash,title,
                      media_path,status,scheduled_for,created_at) VALUES (?,?,?,'youtube','slot','x','test','sample.mp4',
                      'scheduled',?,?)""", [("a", "1", None, stamp, stamp), ("b", None, "1", stamp, stamp)])
    before = snapshot.read_bytes()
    wid, other = workspace(runtime), workspace(runtime)

    def run(target=wid):
        return rehearse_library(runtime, target, snapshot, frozen, stage, "Asia/Kolkata")

    with pytest.raises(ValueError, match="separate"):
        rehearse_library(runtime, wid, snapshot, frozen, frozen / "archive", "UTC")
    first = run()
    assert run() == first
    assert snapshot.read_bytes() == before and original.read_bytes() == video
    assert first["unassigned_history"] == ["a", "b"]
    projects = first["mapping"]["legacy_projects"]
    assert len(set(projects.values())) == 2
    assert first["missing_assets"] == [projects["short:1"] + ":thumbnail"]
    assert len(first["mapping"]["legacy_assets"]) == 10
    assert len(first["objects"]) == len(list((stage / str(wid)).iterdir())) == 6
    for key, size in first["objects"].items():
        data = (stage / key).read_bytes()
        assert len(data) == size and b"never import" not in data
        assert key == f"{wid}/{hashlib.sha256(data).hexdigest()}"
    with workspace_transaction(runtime, other) as conn:
        for table in ("legacy_assets", "legacy_projects", "legacy_publication_projects"):
            assert not conn.scalar(text(f"SELECT count(*) FROM {table}"))
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts WHERE paused AND state='reconnect_required'")) == 1
        assert conn.scalar(text("SELECT count(*) FROM legacy_projects WHERE rights_state='unverified'")) == 2
        rows = conn.execute(text("""SELECT p.legacy_id, j.kind, a.object_key FROM legacy_publications p
            JOIN legacy_publication_projects l ON p.id=l.publication_id
            JOIN legacy_projects j ON l.project_id=j.id JOIN legacy_assets a ON a.project_id=j.id
            WHERE a.kind='definition' AND p.account_id IS NULL ORDER BY p.legacy_id""")).all()
        assert [(r.legacy_id, r.kind) for r in rows] == [("a", "short"), ("b", "longform")]
        short, long = [json.loads((stage / r.object_key).read_bytes()) for r in rows]
        assert short["subtitle_cues_json"][0]["text"] == "edited"
        assert long["chapters_json"][0]["title"] == "start"
    assert set(first["objects"]).isdisjoint(run(other)["objects"])

    damaged = stage / str(wid) / hashlib.sha256(video).hexdigest()
    damaged.write_bytes(b"x" * len(video))
    with pytest.raises(ValueError, match="checksum"):
        run()
    assert damaged.read_bytes() == b"x" * len(video)
    damaged.write_bytes(video)
    assert run() == first
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.execute("UPDATE clips SET title='changed'")
        db.execute("INSERT INTO social_accounts(id,platform,account_id,updated_at) VALUES ('new','tiktok','x',?)",
                   (stamp,))
    with pytest.raises(ValueError, match="drift in legacy_assets"):
        run()
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 1

    # Use the original backup bytes again for the receipt.
    snapshot.write_bytes(before)
    # Restore from a copy without consulting the original SQLite or media tree.
    import shutil
    report = verify_library(runtime, wid, snapshot, frozen, stage, "Asia/Kolkata")
    receipt = report.pop("manifest_key").split("/")[1]
    restored = tmp_path / "restored"
    shutil.copytree(stage / str(wid), restored / str(wid))
    assert check_archive(restored, wid, receipt) == report
    with pytest.raises(ValueError, match="reference"):
        check_archive(restored, wid, "../invalid")
    with pytest.raises(ValueError, match="Missing archive manifest"):
        check_archive(stage, other, receipt)
    (restored / next(iter(first["objects"]))).write_bytes(b"broken")
    with pytest.raises(ValueError, match="length mismatch"):
        check_archive(restored, wid, receipt)

    assert verify_library(runtime, wid, snapshot, frozen, stage, "Asia/Kolkata")["manifest_key"].endswith(receipt)
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.execute("INSERT INTO social_accounts(id,platform,account_id,updated_at) VALUES ('new','tiktok','x',?)",
                   (stamp,))
    with pytest.raises(ValueError, match="drift in accounts"):
        run()
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 1
        assert conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts")) == receipt


def test_preview_frozen_delta(runtime, tmp_path):
    import sqlite3
    from contextlib import closing

    from backend.database import SCHEMA_SQL
    from backend.tenant.delta import preview_delta
    from backend.tenant.snapshot import verify_library

    wid = workspace(runtime)
    frozen = tmp_path / "frozen"
    stage = tmp_path / "stage"
    candidate = tmp_path / "candidate"
    media = frozen / "originals" / "video.mp4"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"frozen media fixture")
    snapshot = frozen / "library.db"
    stamp = "2026-12-28T05:30:00+05:30"
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.executescript(SCHEMA_SQL)
        db.execute("""INSERT INTO videos(id,title,filename,file_path,created_at,updated_at)
                      VALUES ('v','fixture','video.mp4','video.mp4',?,?)""", (stamp, stamp))
        db.execute("""INSERT INTO publish_queue(id,platform,content_hash,title,media_path,status,created_at)
                      VALUES ('old','youtube','a','title','video.mp4','published',?)""", (stamp,))

    def preview():
        return preview_delta(runtime, wid, stage, snapshot, frozen, candidate)

    stage.mkdir()
    with pytest.raises(ValueError, match="sealed"):
        preview()
    receipt = verify_library(runtime, wid, snapshot, frozen, stage, "Asia/Kolkata")
    no_change = preview()
    assert no_change["snapshot_changed"] is False
    assert not any(ids for group in no_change["changes"].values() for ids in group.values())
    with pytest.raises(ValueError, match="separate"):
        preview_delta(runtime, wid, stage, snapshot, frozen, stage)
    media.write_bytes(b"changed fixture")
    files_only = preview()
    assert files_only["snapshot_changed"] is False
    assert files_only["changes"]["legacy_sources"]["changed"] == ["v"]
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.execute("DELETE FROM publish_queue WHERE id='old'")
        db.execute("UPDATE videos SET title='new title'")
        db.execute("""INSERT INTO social_accounts(id,platform,account_id,updated_at)
                      VALUES ('new','youtube','channel',?)""", (stamp,))
    delta = preview()
    assert delta == preview() and delta["snapshot_changed"]
    assert delta["changes"]["accounts"]["added"] == ["new"]
    assert delta["changes"]["legacy_publications"]["removed"] == ["old"]
    assert len(delta["changes"]["legacy_assets"]["changed"]) == 2
    assert (candidate / delta["preview_key"]).is_file()
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 0
        assert conn.scalar(text("SELECT legacy_id FROM legacy_publications")) == "old"
        assert conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts")) == receipt["manifest_key"].split("/")[1]


def test_import_writer_disconnect_and_seal(runtime, postgres, tmp_path):
    import sqlite3
    import time
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing

    from backend.database import SCHEMA_SQL
    from backend.tenant.snapshot import verify_library

    wid, other = workspace(runtime), workspace(runtime)
    snapshot = tmp_path / "library.db"
    frozen = tmp_path / "backup"
    (frozen / "originals").mkdir(parents=True)
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.executescript(SCHEMA_SQL)
    insert = text("""INSERT INTO accounts(workspace_id,provider,external_id,label,timezone,legacy_id)
                     VALUES (:w,'youtube','fixture','fixture','UTC',:slot)""")

    def seal():
        return verify_library(runtime, wid, snapshot, frozen, tmp_path / "stage", "UTC")

    with ThreadPoolExecutor(max_workers=1) as worker, postgres.connect() as writer:
        writer.exec_driver_sql("SET LOCAL ROLE clipper_test_runtime")
        writer.execute(text("SELECT set_config('clipper.workspace_id',:w,true)"), {"w": str(wid)})
        pid = writer.scalar(text("SELECT pg_backend_pid()"))
        writer.execute(insert, {"w": wid, "slot": "uncommitted"})
        waiting = worker.submit(seal)
        with postgres.begin() as observer:
            for _ in range(150):
                if observer.scalar(text("SELECT EXISTS (SELECT FROM pg_stat_activity "
                                        "WHERE :pid = ANY(pg_blocking_pids(pid)))"), {"pid": pid}):
                    break
                time.sleep(0.02)
            else:
                pytest.fail("Second importer did not wait for the first writer")
            observer.exec_driver_sql("SET LOCAL ROLE clipper_test_runtime")
            observer.exec_driver_sql("SET LOCAL lock_timeout='1s'")
            observer.execute(text("SELECT set_config('clipper.workspace_id',:w,true)"), {"w": str(other)})
            observer.execute(insert, {"w": other, "slot": "independent"})
        assert not waiting.done()
        writer.invalidate()  # Abruptly disconnect with an uncommitted insert.
        assert waiting.result(timeout=15)["counts"]["accounts"] == 0
    with pytest.raises(DBAPIError) as error, workspace_transaction(runtime, wid) as conn:
        conn.execute(insert, {"w": wid, "slot": "late"})
    assert error.value.orig.sqlstate == "55000"
    with workspace_transaction(runtime, wid) as conn:
        assert conn.scalar(text("SELECT count(*) FROM accounts")) == 0
        assert conn.scalar(text("SELECT count(*) FROM rehearsal_receipts")) == 1
        conn.execute(insert, {"w": wid, "slot": None})
    with workspace_transaction(runtime, other) as conn:
        assert conn.scalar(text("SELECT legacy_id FROM accounts")) == "independent"


def test_rebuild_sealed_catalog_in_fresh_database(runtime, postgres, tmp_path):
    import sqlite3
    from contextlib import closing

    from sqlalchemy import create_engine, event
    from backend.database import SCHEMA_SQL
    from backend.tenant.database import migrate
    from backend.tenant.snapshot import verify_library

    wid = workspace(runtime)
    frozen = tmp_path / "offline"
    original = frozen / "originals" / "sample.mp4"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"isolated recovery test")
    snapshot = frozen / "copy.db"
    stamp = "2026-12-28T05:30:00+05:30"
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.executescript(SCHEMA_SQL)
        db.execute("""INSERT INTO videos(id,title,filename,file_path,created_at,updated_at)
                      VALUES ('v','fixture','sample.mp4','sample.mp4',?,?)""", (stamp, stamp))
        db.execute("""INSERT INTO clips(id,video_id,cycle_id,clip_index,title,start_time,end_time,duration,
                      created_at,updated_at) VALUES ('c','v','cycle',1,'clip',0,30,30,?,?)""", (stamp, stamp))
        db.execute("""INSERT INTO publish_queue(id,clip_id,platform,content_hash,title,media_path,status,
                      platform_post_id,created_at) VALUES ('post','c','youtube','a','title','sample.mp4',
                      'published','0007',?)""", (stamp,))
    baseline = verify_library(runtime, wid, snapshot, frozen, tmp_path / "first", "UTC")
    digest = baseline["manifest_key"].split("/")[1]
    # Both databases belong to this test run's disposable loopback cluster.
    with postgres.connect().execution_options(isolation_level="AUTOCOMMIT") as admin:
        admin.exec_driver_sql("CREATE DATABASE recovery_drill")
    url = postgres.url.set(database="recovery_drill")
    setup = create_engine(url, hide_parameters=True)
    try:
        with setup.begin() as admin:
            migrate(admin)
            admin.execute(text("INSERT INTO workspaces(id,name) VALUES (:w,'recovery')"), {"w": wid})
            admin.exec_driver_sql("GRANT SELECT ON workspaces, memberships, login_sessions TO clipper_test_runtime")
            admin.exec_driver_sql("""GRANT SELECT, INSERT ON accounts, legacy_sources, legacy_publications,
                                  legacy_projects, legacy_assets, legacy_publication_projects, rehearsal_receipts
                                  TO clipper_test_runtime""")
    finally:
        setup.dispose()
    recovery = create_engine(url, hide_parameters=True)

    @event.listens_for(recovery, "connect")
    def restricted(dbapi, _):
        dbapi.execute("SET ROLE clipper_test_runtime")
        dbapi.commit()

    try:
        def rebuild(expected):
            return verify_library(recovery, wid, snapshot, frozen, tmp_path / "second", "UTC",
                                  expected_manifest_sha256=expected)

        with pytest.raises(ValueError, match="retained receipt"):
            rebuild("0" * 64)
        with workspace_transaction(recovery, wid) as conn:
            assert conn.scalar(text("SELECT count(*) FROM rehearsal_receipts")) == 0
        assert rebuild(digest) == baseline
        with workspace_transaction(recovery, wid) as conn:
            assert conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts")) == digest
            assert conn.execute(text("SELECT remote_id, account_id FROM legacy_publications")).one() == ("0007", None)
            assert conn.scalar(text("SELECT rights_state FROM legacy_projects")) == "unverified"
    finally:
        recovery.dispose()
