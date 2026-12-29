"""Nested folders for workspace distribution assets. Add-only membership."""

from alembic import op

revision = "0009_collections"
down_revision = "0008_distribution"


def upgrade():
    op.execute("""CREATE TABLE asset_folders (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), workspace_id uuid NOT NULL REFERENCES workspaces(id),
        name text NOT NULL CHECK(length(btrim(name)) BETWEEN 1 AND 80), parent uuid,
        UNIQUE(workspace_id,id), FOREIGN KEY(workspace_id,parent) REFERENCES asset_folders(workspace_id,id),
        CHECK(parent IS DISTINCT FROM id))""")
    op.execute("""CREATE UNIQUE INDEX folder_siblings ON asset_folders
        (workspace_id,coalesce(parent::text,''),lower(name))""")
    op.execute("""CREATE TABLE folder_assets (
        workspace_id uuid NOT NULL, folder uuid NOT NULL, asset uuid NOT NULL,
        PRIMARY KEY(workspace_id,folder,asset),
        FOREIGN KEY(workspace_id,folder) REFERENCES asset_folders(workspace_id,id),
        FOREIGN KEY(workspace_id,asset) REFERENCES distribution_assets(workspace_id,id))""")
    for name in ("asset_folders", "folder_assets"):
        op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY workspace_only ON {name} USING
            (workspace_id=nullif(current_setting('clipper.workspace_id',true),'')::uuid)""")


def downgrade():
    raise RuntimeError("Preserve workspace collection history")
