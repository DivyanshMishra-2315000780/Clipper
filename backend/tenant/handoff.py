"""Private operator drill. Never grant delivery, connect a provider or modify the input SQLite file."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import shutil
import sqlite3
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from backend.tenant.archive import check_archive
from backend.tenant.database import workspace_transaction
from backend.tenant.delta import preview_delta
from backend.tenant.snapshot import _lock_workspace


@dataclass(frozen=True)
class Replica:
    source: Path
    snapshot_sha256: str
    guard: sqlite3.Connection


@contextmanager
def frozen_replica(snapshot: Path, replica: Path):
    """Exclusively create a scratch replica and exclude competing SQLite writers for the drill."""
    source = snapshot.resolve(strict=True)
    if any(Path(str(source) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
        raise ValueError("Use a checkpointed offline snapshot")
    if any(Path(str(replica) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
        raise ValueError("Use a new private replica location")
    with source.open("rb") as original, replica.open("xb") as copy:
        shutil.copyfileobj(original, copy)
    with replica.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    with closing(sqlite3.connect(replica, timeout=0)) as guard:
        guard.execute("PRAGMA trusted_schema=OFF")
        if guard.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise ValueError("Use an offline DELETE-journal backup for the drill")
        # Persist the fence first. An operator crash must leave the disposable
        # replica closed to application writes even after SQLite releases its lock.
        guard.execute("BEGIN IMMEDIATE")
        tables = guard.execute("SELECT name FROM sqlite_schema WHERE type='table' "
                               "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        guard.execute("CREATE TABLE drill_control (id INTEGER PRIMARY KEY CHECK(id=1), released INTEGER NOT NULL, workspace TEXT)")
        guard.execute("INSERT INTO drill_control VALUES (1,0,NULL)")
        for index, (name,) in enumerate(tables):
            quoted = name.replace('"', '""')
            for action in ("INSERT", "UPDATE", "DELETE"):
                guard.execute(f"""CREATE TRIGGER freeze_{index}_{action} BEFORE {action} ON "{quoted}"
                    WHEN NOT EXISTS (SELECT 1 FROM drill_control WHERE id=1 AND released=1)
                    BEGIN SELECT RAISE(ABORT, 'Replica frozen'); END""")
        guard.commit()
        guard.execute("BEGIN IMMEDIATE")
        yield Replica(source, digest, guard)


def release_replica(engine: Engine, workspace: UUID, staging: Path, replica: Replica):
    """Only release the scratch copy after a matching verified rollback."""
    with workspace_transaction(engine, workspace) as conn:
        digest = conn.scalar(text("""SELECT r.manifest_sha256 FROM rehearsal_receipts r
             JOIN rehearsal_handoffs h USING (workspace_id)
             WHERE r.workspace_id=:w AND h.phase='restored' AND h.delivery_suspended"""), {"w": workspace})
    bound = replica.guard.execute("SELECT workspace FROM drill_control WHERE id=1 AND released=0").fetchone()
    if not digest or bound != (str(workspace),) or (
        check_archive(staging, workspace, digest)["snapshot_sha256"] != replica.snapshot_sha256
    ):
        raise ValueError("Rollback is not verified for this copy")
    replica.guard.execute("UPDATE drill_control SET released=1 WHERE id=1")
    replica.guard.commit()


def start_drill(engine: Engine, workspace: UUID, staging: Path, replica: Replica,
                frozen_root: Path, candidate: Path) -> UUID:
    """Only hand off an exact final freeze. A changed delta requires a new verified baseline."""
    if not replica.guard.in_transaction:
        raise ValueError("Freeze the replica first")
    if replica.guard.execute("SELECT workspace FROM drill_control WHERE id=1").fetchone() != (None,):
        raise ValueError("Handoff already started")
    preview = preview_delta(engine, workspace, staging, replica.source, frozen_root, candidate)
    if preview["snapshot_sha256"] != replica.snapshot_sha256:
        raise ValueError("Replica and snapshot disagree")
    if preview["missing_assets"] or preview["snapshot_changed"] or any(
        ids for table in preview["changes"].values() for ids in table.values()
    ):
        raise ValueError("Reconcile missing assets or changed inputs before handoff")
    with workspace_transaction(engine, workspace) as conn:
        digest = _lock_workspace(conn, workspace)
        if digest != preview["baseline_manifest"]:
            raise ValueError("Baseline changed")
        if conn.scalar(text("SELECT EXISTS (SELECT FROM accounts WHERE legacy_id IS NULL OR grant_id IS NOT NULL)")):
            raise ValueError("Use an isolated rehearsal workspace")
        epoch = conn.scalar(text("""INSERT INTO rehearsal_handoffs(workspace_id, phase, delta_sha256)
            VALUES (:w, 'postgres', :digest) ON CONFLICT DO NOTHING RETURNING epoch"""),
            {"w": workspace, "digest": preview["preview_key"].split("/")[1]})
        if not epoch:
            raise ValueError("Handoff already started")
        replica.guard.execute("UPDATE drill_control SET workspace=? WHERE id=1", (str(workspace),))
        return epoch


def probe_writer(engine: Engine, workspace: UUID, epoch: UUID):
    """Exercise the real account write boundary, then discard the test row before committing."""
    with workspace_transaction(engine, workspace) as conn:
        conn.execute(text("SELECT set_config('clipper.rehearsal_epoch', :e, true)"), {"e": str(epoch)})
        if not conn.scalar(text("SELECT EXISTS (SELECT FROM rehearsal_handoffs WHERE workspace_id=:w)"),
                           {"w": workspace}):
            raise ValueError("Missing rehearsal handoff")
        savepoint = conn.begin_nested()
        conn.execute(text("""INSERT INTO accounts(workspace_id, provider, external_id, label, timezone)
            VALUES (:w, 'offline', :e, 'Offline write check', 'UTC')"""), {"w": workspace, "e": str(epoch)})
        savepoint.rollback()


def suspend_drill(engine: Engine, workspace: UUID) -> None:
    """Commit suspension separately. A failed review must never reactivate the writer."""
    with workspace_transaction(engine, workspace) as conn:
        _lock_workspace(conn, workspace)
        if not conn.scalar(text("""UPDATE rehearsal_handoffs SET phase='reconciling', held_at=now(),
            epoch=gen_random_uuid() WHERE workspace_id=:w AND phase='postgres' RETURNING true"""), {"w": workspace}):
            raise ValueError("No active drill")


def restore_drill(engine: Engine, workspace: UUID, staging: Path, observations: dict[str, tuple[str, str]]) -> None:
    """Match independently supplied (provider, remote ID) pairs. No network side effects."""
    with workspace_transaction(engine, workspace) as conn:
        digest = conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts WHERE workspace_id=:w"),
                             {"w": workspace})
    if not digest:
        raise ValueError("Missing baseline")
    manifest = check_archive(staging, workspace, digest)
    with workspace_transaction(engine, workspace) as conn:
        if _lock_workspace(conn, workspace) != digest:
            raise ValueError("Baseline changed")
        if conn.scalar(text("SELECT phase FROM rehearsal_handoffs WHERE workspace_id=:w"),
                       {"w": workspace}) != "reconciling":
            raise ValueError("Suspend the writer before rollback")
        if conn.scalar(text("SELECT EXISTS (SELECT FROM accounts WHERE legacy_id IS NULL OR grant_id IS NOT NULL)")):
            raise ValueError("Reconcile new account writes before rollback")
        rows = conn.execute(text("""SELECT id, legacy_id, provider, remote_id, historical_status
                                    FROM legacy_publications ORDER BY legacy_id""")).all()
        if {r.legacy_id: str(r.id) for r in rows} != manifest["mapping"]["legacy_publications"]:
            raise ValueError("History mapping changed")
        expected = {}
        for row in rows:
            if row.historical_status in {"pending_approval", "scheduled", "cancelled", "export_ready"} and not row.remote_id:
                continue
            if row.historical_status != "published" or not (row.remote_id or "").strip():
                raise ValueError("Unknown external outcome requires review")
            expected[row.legacy_id] = (row.provider, row.remote_id)
        if observations != expected or len(set(expected.values())) != len(expected):
            raise ValueError("Missing, duplicate or mismatched external evidence")
        evidence = sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
        conn.execute(text("""UPDATE rehearsal_handoffs SET phase='restored', restored_at=now(),
            evidence_sha256=:e WHERE workspace_id=:w"""), {"w": workspace, "e": evidence})
