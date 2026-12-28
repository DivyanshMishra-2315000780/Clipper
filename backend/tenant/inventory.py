"""Account for rows deliberately outside the offline project archive."""
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
import sqlite3


MAPPED = {"videos", "transcripts", "clips", "longform_projects", "publish_queue", "social_accounts"}
EXCLUDED = {
    "app_settings", "activity_logs", "publishing_authorization", "jobs", "upload_sessions",
    "analytics_metrics", "learning_insights", "youtube_intel", "discovery_items", "highlights", "scenes",
}


def snapshot_digest(snapshot: Path) -> str:
    with snapshot.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def inspect_inventory(snapshot: Path, manifest: dict) -> dict:
    """Return only table counts. Never copy settings, credentials, jobs or analytics values."""
    path = snapshot.resolve(strict=True)
    if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise ValueError("Use a checkpointed offline backup")
    if snapshot_digest(path) != manifest["snapshot_sha256"]:
        raise ValueError("Inventory requires the exact sealed snapshot")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")
                  if not name.startswith("sqlite_")}
        if tables - MAPPED - EXCLUDED or MAPPED - tables:
            raise ValueError("Unexpected snapshot schema requires review")
        counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in sorted(tables)}
    if snapshot_digest(path) != manifest["snapshot_sha256"]:
        raise ValueError("Snapshot changed while counting rows")
    mapping = manifest["mapping"]
    expected = {
        "videos": len(mapping["legacy_sources"]),
        "clips": sum(k.startswith("short:") for k in mapping["legacy_projects"]),
        "longform_projects": sum(k.startswith("longform:") for k in mapping["legacy_projects"]),
        "transcripts": sum(k.endswith(":transcript") for k in mapping["legacy_assets"]),
        "publish_queue": len(mapping["legacy_publications"]),
        "social_accounts": len(mapping["accounts"]) + len(manifest["skipped_slots"]),
    }
    if any(counts[key] != value for key, value in expected.items()):
        raise ValueError("Source rows do not reconcile with sealed archive")
    return {"source_counts": expected, "excluded_counts": {k: v for k, v in counts.items() if k in EXCLUDED}}
