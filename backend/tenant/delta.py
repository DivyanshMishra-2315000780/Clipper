"""Compare a new offline freeze against sealed mappings without mutating either catalog."""
from pathlib import Path
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from backend.tenant.archive import Archive, check_archive
from backend.tenant.database import workspace_transaction
from backend.tenant.inventory import inspect_inventory, snapshot_digest
from backend.tenant.snapshot import _read_snapshot


def preview_delta(engine: Engine, workspace: UUID, staging: Path, snapshot: Path,
                  frozen_root: Path, candidate: Path) -> dict:
    """Materialize a private candidate tree. A preview cannot apply changes or trigger delivery."""
    stage, target = staging.resolve(strict=True), candidate.resolve()
    if stage.is_relative_to(target) or target.is_relative_to(stage):
        raise ValueError("Use a separate candidate directory")
    with workspace_transaction(engine, workspace) as conn:
        receipt = conn.scalar(text("SELECT manifest_sha256 FROM rehearsal_receipts WHERE workspace_id=:w"),
                              {"w": workspace})
    if not receipt:
        raise ValueError("A sealed rehearsal is required")
    baseline = check_archive(stage, workspace, receipt)
    archive = Archive(frozen_root, candidate, workspace)
    fingerprint = snapshot_digest(snapshot)
    tables, skipped = _read_snapshot(snapshot, frozen_root / "originals", workspace, baseline["timezone"], archive)
    if snapshot_digest(snapshot) != fingerprint:
        raise ValueError("Candidate snapshot changed")
    changes = {}
    with workspace_transaction(engine, workspace) as conn:
        for table, rows in tables.items():
            # All SQL identifiers come from the importer, never the manifest.
            columns = ", ".join(rows[0]) if rows else "id, legacy_id"
            prior = conn.execute(text(f"SELECT {columns} FROM {table} WHERE workspace_id=:w "
                                      "AND legacy_id IS NOT NULL"), {"w": workspace}).mappings()
            prior = {row["legacy_id"]: dict(row) for row in prior}
            if {k: str(v["id"]) for k, v in prior.items()} != baseline["mapping"][table]:
                raise ValueError("Stored mappings differ from the rehearsal receipt")
            if table == "legacy_assets" and rows:
                if any(baseline["asset_objects"][str(r["id"])] != r["object_key"] for r in prior.values()):
                    raise ValueError("Stored object references differ from the rehearsal receipt")
            current = {r["legacy_id"]: r for r in rows}
            if len(current) != len(rows):
                raise ValueError("Duplicate candidate identity")
            changes[table] = dict(
                added=sorted(current.keys() - prior.keys()),
                removed=sorted(prior.keys() - current.keys()),
                changed=sorted(k for k in prior.keys() & current.keys() if prior[k] != current[k]),
            )
    assets = tables["legacy_assets"]
    inventory = inspect_inventory(snapshot, baseline) if fingerprint == baseline["snapshot_sha256"] else None
    report = dict(version=1, workspace=str(workspace), baseline_manifest=receipt, inventory=inventory,
                  snapshot_sha256=fingerprint, snapshot_changed=fingerprint != baseline["snapshot_sha256"],
                  changes=changes, skipped_slots=skipped,
                  unassigned_history=[p["legacy_id"] for p in tables["legacy_publications"]],
                  missing_assets=[a["legacy_id"] for a in assets if a["object_key"] is None],
                  asset_objects={str(a["id"]): a["object_key"] for a in assets})
    return dict(report, preview_key=archive.metadata(report)["object_key"])
