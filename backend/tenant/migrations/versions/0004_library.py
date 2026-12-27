"""An inert catalog of archived editor projects and their verified file references."""
from alembic import op

revision = "0004_library"
down_revision = "0003_oidc"


def upgrade():
    common = """
        id uuid PRIMARY KEY, workspace_id uuid NOT NULL REFERENCES workspaces(id),
        legacy_id text NOT NULL, source_id uuid NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE(workspace_id, legacy_id), UNIQUE(workspace_id, id),
        FOREIGN KEY(workspace_id, source_id) REFERENCES legacy_sources(workspace_id, id)
    """
    op.execute(f"""CREATE TABLE legacy_projects (
        {common}, kind text NOT NULL CHECK(kind IN ('short','longform')),
        historical_status text NOT NULL, source_updated_at timestamptz NOT NULL,
        rights_state text NOT NULL DEFAULT 'unverified' CHECK(rights_state='unverified'),
        UNIQUE(workspace_id, source_id, id)
    )""")
    op.execute(f"""CREATE TABLE legacy_assets (
        {common}, project_id uuid, kind text NOT NULL,
        object_key text, sha256 text, size_bytes bigint,
        CHECK ((sha256 IS NULL AND object_key IS NULL AND size_bytes IS NULL) OR
               (sha256 IS NOT NULL AND sha256 ~ '^[0-9a-f]{{64}}$' AND size_bytes IS NOT NULL
                AND size_bytes > 0 AND object_key IS NOT NULL AND object_key=workspace_id::text || '/' || sha256)),
        FOREIGN KEY(workspace_id, source_id, project_id)
            REFERENCES legacy_projects(workspace_id, source_id, id)
    )""")
    op.execute("""ALTER TABLE legacy_publications
                  ADD CONSTRAINT history_source_identity UNIQUE(workspace_id, source_id, id)""")
    op.execute(f"""CREATE TABLE legacy_publication_projects (
        {common}, project_id uuid NOT NULL, publication_id uuid NOT NULL,
        UNIQUE(workspace_id, source_id, publication_id),
        FOREIGN KEY(workspace_id, source_id, publication_id)
            REFERENCES legacy_publications(workspace_id, source_id, id),
        FOREIGN KEY(workspace_id, source_id, project_id)
            REFERENCES legacy_projects(workspace_id, source_id, id)
    )""")
    for table in ("legacy_projects", "legacy_assets", "legacy_publication_projects"):
        if table != "legacy_projects":
            op.execute(f"CREATE INDEX {table}_parent ON {table}(workspace_id, source_id, project_id)")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY workspace_only ON {table} USING (
            workspace_id = nullif(current_setting('clipper.workspace_id', true), '')::uuid
        )""")


def downgrade():
    raise RuntimeError("Preserve the archive. Disable import and revert application readers.")
