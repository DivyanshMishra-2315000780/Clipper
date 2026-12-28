"""Rehearse a frozen legacy catalog import. Credentials and jobs are never copied."""
import hashlib
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Engine

from backend.tenant.archive import Archive, frozen_path
from backend.tenant.database import workspace_transaction
from backend.tenant.library import collect_library


def _instant(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Ambiguous timestamp in snapshot. Supply an explicit UTC offset.")
    return stamp.astimezone(timezone.utc)


def _fingerprint(root: Path, filename: str | None):
    if not filename:
        return None, None
    # Legacy absolute paths can point at live media. Resolve only the base
    # filename inside the operator-supplied frozen originals directory.
    path = frozen_path(root, filename)
    if not path.is_file():
        return None, None
    before = path.stat()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Original changed while hashing")
    return digest, before.st_size


def _read_snapshot(snapshot: Path, originals: Path, wid: UUID, zone: str, archive: Archive | None = None):
    ZoneInfo(zone)
    root = originals.resolve(strict=True)
    if archive and root != archive.root / "originals":
        raise ValueError("Invalid frozen originals directory")
    db = snapshot.resolve(strict=True)
    if not root.is_dir() or not db.is_file():
        raise ValueError("Supply a frozen database file and originals directory")
    if any(Path(str(db) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise ValueError("Supply a checkpointed offline SQLite backup")
    rows = {"accounts": [], "legacy_sources": [], "legacy_publications": []}

    def identity(table, legacy):
        return {"id": uuid5(wid, f"{table}:{legacy}"), "workspace_id": wid, "legacy_id": legacy}

    with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as sql:
        before = db.stat()
        sql.row_factory = sqlite3.Row
        sql.execute("PRAGMA trusted_schema=OFF")
        sql.execute("PRAGMA query_only=ON")
        if sql.execute("PRAGMA quick_check").fetchone()[0] != "ok" or sql.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Inconsistent SQLite snapshot")
        skipped = []
        for row in sql.execute("SELECT id, platform, account_id, account_name FROM social_accounts ORDER BY id"):
            if not (row["account_id"] or "").strip():
                skipped.append(row["id"])
                continue
            rows["accounts"].append(dict(
                identity("accounts", row["id"]), provider=row["platform"], external_id=row["account_id"],
                label=row["account_name"] or "", timezone=zone, paused=True, state="reconnect_required",
            ))
        sources = {}
        for row in sql.execute("SELECT id, file_path, created_at FROM videos ORDER BY id"):
            fields = identity("legacy_sources", row["id"])
            if archive:
                blob = archive.media("originals", row["file_path"])
                digest, size = blob["sha256"], blob["size_bytes"]
            else:
                digest, size = _fingerprint(root, row["file_path"])
            sources[row["id"]] = fields["id"]
            rows["legacy_sources"].append(dict(
                fields, sha256=digest, size_bytes=size, source_created_at=_instant(row["created_at"]),
            ))
        for row in sql.execute("""
            SELECT p.id, p.platform, p.platform_post_id, p.status, p.scheduled_for, p.clip_id, p.longform_id,
                   c.video_id AS short_source, l.video_id AS long_source
            FROM publish_queue p LEFT JOIN clips c ON p.clip_id=c.id
            LEFT JOIN longform_projects l ON p.longform_id=l.id ORDER BY p.id
        """):
            if row["clip_id"] and row["longform_id"]:
                raise ValueError("Ambiguous publication source")
            source = row["short_source"] or row["long_source"]
            if (row["clip_id"] or row["longform_id"]) and source not in sources:
                raise ValueError("Publication references missing media record")
            # Legacy platform slots can be rebound. Never infer a historical
            # channel from the slot's current external ID.
            rows["legacy_publications"].append(dict(
                identity("legacy_publications", row["id"]), provider=row["platform"], account_id=None,
                source_id=sources.get(source), remote_id=row["platform_post_id"], historical_status=row["status"],
                due_at=_instant(row["scheduled_for"]) if row["scheduled_for"] else None,
            ))
        if archive:
            collect_library(sql, archive, wid, rows)
        after = db.stat()
        if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
            raise ValueError("Snapshot changed during rehearsal")
    return rows, skipped


def rehearse_import(engine: Engine, workspace: UUID, snapshot: Path, originals: Path, zone: str) -> dict:
    """Apply a catalog to a dedicated rehearsal workspace or reject drift atomically."""
    tables, skipped = _read_snapshot(snapshot, originals, workspace, zone)
    return _commit(engine, workspace, tables, skipped)


def rehearse_library(engine: Engine, workspace: UUID, snapshot: Path, frozen_root: Path,
                     staging: Path, zone: str) -> dict:
    """Stage a private frozen media tree and commit only a fully reconciled catalog."""
    with workspace_transaction(engine, workspace) as conn:
        if not conn.scalar(text("SELECT id FROM workspaces WHERE id=:w"), {"w": workspace}):
            raise ValueError("Unknown rehearsal workspace")
    archive = Archive(frozen_root, staging, workspace)
    tables, skipped = _read_snapshot(snapshot, frozen_root / "originals", workspace, zone, archive)
    result = _commit(engine, workspace, tables, skipped)
    assets = tables["legacy_assets"]
    result["missing_assets"] = [r["legacy_id"] for r in assets if r["object_key"] is None]
    result["asset_objects"] = {str(r["id"]): r["object_key"] for r in assets}
    result["objects"] = {r["object_key"]: r["size_bytes"] for r in assets if r["object_key"]}
    return result


def _lock_workspace(conn, workspace):
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:wid, 0))"), {"wid": str(workspace)})
    return conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts WHERE workspace_id=:w"),
                       {"w": workspace})


def _commit(engine, workspace, tables, skipped):
    manifest = {}
    with workspace_transaction(engine, workspace) as conn:
        if not conn.scalar(text("SELECT id FROM workspaces WHERE id=:w"), {"w": workspace}):
            raise ValueError("Unknown rehearsal workspace")
        sealed = _lock_workspace(conn, workspace)
        for table, rows in tables.items():
            # Table and column identifiers are constant application-owned keys.
            if rows:
                names = list(rows[0])
                cols = ", ".join(names)
                params = ", ".join(":" + key for key in names)
                if not sealed:
                    conn.execute(text(f"INSERT INTO {table} ({cols}) VALUES ({params}) "
                                      "ON CONFLICT (workspace_id, legacy_id) DO NOTHING"), rows)
                actual = conn.execute(text(f"SELECT {cols} FROM {table} WHERE workspace_id=:w "
                                           "AND legacy_id IS NOT NULL"), {"w": workspace}).mappings()
                if {r["legacy_id"]: dict(r) for r in actual} != {r["legacy_id"]: r for r in rows}:
                    raise ValueError(f"Snapshot drift in {table}. Reconcile before retry.")
            count = conn.scalar(text(f"SELECT count(*) FROM {table} WHERE workspace_id=:w AND legacy_id IS NOT NULL"),
                                {"w": workspace})
            if count != len(rows):
                raise ValueError(f"Snapshot row count mismatch in {table}")
            manifest[table] = {r["legacy_id"]: str(r["id"]) for r in rows}
    return {
        "mapping": manifest,
        "skipped_slots": skipped,
        "missing_originals": [r["legacy_id"] for r in tables["legacy_sources"] if r["sha256"] is None],
        "unassigned_history": list(manifest["legacy_publications"]),
    }


def verify_library(engine: Engine, workspace: UUID, snapshot: Path, frozen_root: Path,
                   staging: Path, zone: str, *, expected_manifest_sha256: str | None = None) -> dict:
    """Issue an immutable manifest only after two identical local imports."""
    def fingerprint():
        with snapshot.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    before = fingerprint()
    first = rehearse_library(engine, workspace, snapshot, frozen_root, staging, zone)
    second = rehearse_library(engine, workspace, snapshot, frozen_root, staging, zone)
    if second != first or before != fingerprint():
        raise ValueError("Rehearsals disagree. Preserve both inputs and reconcile.")
    first.update(version=1, workspace=str(workspace), timezone=zone, snapshot_sha256=before,
                 counts={table: len(rows) for table, rows in first["mapping"].items()})
    manifest = Archive(frozen_root, staging, workspace).metadata(first)
    if expected_manifest_sha256 is not None and expected_manifest_sha256 != manifest["sha256"]:
        raise ValueError("Rebuilt catalog does not match the retained receipt")
    with workspace_transaction(engine, workspace) as conn:
        previous = _lock_workspace(conn, workspace)
        if previous and previous != manifest["sha256"]:
            raise ValueError("Rehearsal already sealed with a different manifest")
        if not previous:
            # Other importers may have added rows since the second pass. The
            # restricted importer never updates or deletes existing mappings.
            counts = first["counts"]
            for table, expected in counts.items():
                count = conn.scalar(text(f"SELECT count(*) FROM {table} WHERE workspace_id=:w "
                                         "AND legacy_id IS NOT NULL"), {"w": workspace})
                if count != expected:
                    raise ValueError("Catalog changed before recording the receipt")
            conn.execute(text("""INSERT INTO rehearsal_receipts
                (workspace_id, manifest_sha256, sources, projects, assets, missing_assets,
                 skipped_slots, unassigned_posts, paused_accounts)
                VALUES (:w, :digest, :sources, :projects, :assets, :missing, :skipped, :posts, :paused)"""),
                dict(w=workspace, digest=manifest["sha256"], sources=counts["legacy_sources"],
                     projects=counts["legacy_projects"], assets=counts["legacy_assets"],
                     missing=len(first["missing_assets"]), skipped=len(first["skipped_slots"]),
                     posts=len(first["unassigned_history"]), paused=counts["accounts"]))
    return dict(first, manifest_key=manifest["object_key"])
