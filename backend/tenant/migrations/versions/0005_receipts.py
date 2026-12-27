"""A single immutable two-pass rehearsal receipt per isolated workspace."""
from alembic import op

revision = "0005_receipts"
down_revision = "0004_library"


def upgrade():
    op.execute("""CREATE TABLE rehearsal_receipts (
        workspace_id uuid PRIMARY KEY REFERENCES workspaces(id),
        manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
        recorded_at timestamptz NOT NULL DEFAULT now(),
        sources bigint NOT NULL CHECK (sources >= 0),
        projects bigint NOT NULL CHECK (projects >= 0),
        assets bigint NOT NULL CHECK (assets >= 0),
        missing_assets bigint NOT NULL CHECK (missing_assets BETWEEN 0 AND assets),
        skipped_slots bigint NOT NULL CHECK (skipped_slots >= 0),
        unassigned_posts bigint NOT NULL CHECK (unassigned_posts >= 0),
        paused_accounts bigint NOT NULL CHECK (paused_accounts >= 0)
    )""")
    op.execute("ALTER TABLE rehearsal_receipts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rehearsal_receipts FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY workspace_only ON rehearsal_receipts USING (
        workspace_id = nullif(current_setting('clipper.workspace_id', true), '')::uuid
    )""")


def downgrade():
    raise RuntimeError("Keep rehearsal evidence and revert application readers.")
