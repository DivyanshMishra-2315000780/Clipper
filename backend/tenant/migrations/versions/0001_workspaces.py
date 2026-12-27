"""Workspace identities, paused accounts and inert legacy history."""
from alembic import op

revision = "0001_workspaces"
down_revision = None

STAMP = """
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
"""
TENANT = """
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id uuid NOT NULL REFERENCES workspaces(id),
    UNIQUE(workspace_id, id)
"""
TABLES = ("workspaces", "memberships", "accounts", "legacy_sources", "legacy_publications")


def upgrade():
    op.execute(f"""CREATE TABLE workspaces (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        name text NOT NULL CHECK (btrim(name) <> ''),
        {STAMP}
    )""")
    op.execute(f"""CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        issuer text NOT NULL, subject text NOT NULL,
        UNIQUE(issuer, subject), {STAMP}
    )""")
    op.execute(f"""CREATE TABLE memberships (
        {TENANT}, user_id uuid NOT NULL REFERENCES users(id),
        role text NOT NULL CHECK (role IN ('owner','administrator','editor','publisher','analyst','billing')),
        UNIQUE(workspace_id, user_id), {STAMP}
    )""")
    op.execute("CREATE INDEX member_user ON memberships(user_id)")
    op.execute(f"""CREATE TABLE accounts (
        {TENANT}, provider text NOT NULL CHECK (provider = lower(btrim(provider)) AND provider <> ''),
        external_id text NOT NULL CHECK (external_id = btrim(external_id) AND external_id <> ''),
        label text NOT NULL, timezone text NOT NULL,
        paused boolean NOT NULL DEFAULT true,
        state text NOT NULL DEFAULT 'reconnect_required' CHECK (state IN ('reconnect_required','connected','revoked')),
        legacy_id text, UNIQUE(workspace_id, legacy_id),
        UNIQUE(workspace_id, provider, external_id), {STAMP}
    )""")
    op.execute(f"""CREATE TABLE legacy_sources (
        {TENANT}, legacy_id text NOT NULL, source_created_at timestamptz NOT NULL,
        sha256 text CHECK (sha256 ~ '^[0-9a-f]{{64}}$'), size_bytes bigint CHECK (size_bytes >= 0),
        CHECK ((sha256 IS NULL) = (size_bytes IS NULL)),
        UNIQUE(workspace_id, legacy_id), {STAMP}
    )""")
    op.execute(f"""CREATE TABLE legacy_publications (
        {TENANT}, legacy_id text NOT NULL, provider text NOT NULL, account_id uuid,
        source_id uuid, remote_id text, historical_status text NOT NULL, due_at timestamptz,
        FOREIGN KEY(workspace_id, account_id) REFERENCES accounts(workspace_id, id),
        FOREIGN KEY(workspace_id, source_id) REFERENCES legacy_sources(workspace_id, id),
        UNIQUE(workspace_id, legacy_id), {STAMP}
    )""")
    op.execute("CREATE INDEX history_account ON legacy_publications(workspace_id, account_id)")
    op.execute("CREATE INDEX history_source ON legacy_publications(workspace_id, source_id)")
    for table in TABLES:
        key = "id" if table == "workspaces" else "workspace_id"
        predicate = f"{key} = nullif(current_setting('clipper.workspace_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_scope ON {table} USING ({predicate}) WITH CHECK ({predicate})")


def downgrade():
    raise RuntimeError("Preserve tenant history. Revert the application and retain this additive schema.")
