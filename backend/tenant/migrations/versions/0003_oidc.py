"""Browser-bound login handshakes and session-scoped workspace discovery."""
from alembic import op

revision = "0003_oidc"
down_revision = "0002_sessions"


def upgrade():
    # The requested UUID is untrusted until the callback resolves membership.
    op.execute("""CREATE TABLE login_requests (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        state_digest bytea NOT NULL UNIQUE CHECK (octet_length(state_digest)=32),
        verifier_digest bytea NOT NULL CHECK (octet_length(verifier_digest)=32),
        nonce_digest bytea NOT NULL CHECK (octet_length(nonce_digest)=32),
        requested_workspace uuid NOT NULL,
        issuer text NOT NULL, client_id text NOT NULL, redirect_uri text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL DEFAULT now() + interval '10 minutes',
        consumed_at timestamptz
    )""")
    op.execute("CREATE INDEX login_requests_expiry ON login_requests(expires_at)")
    op.execute("ALTER TABLE login_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE login_requests FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY exact_request ON login_requests USING (
        state_digest = decode(nullif(current_setting('clipper.login_state', true), ''), 'hex')
    )""")
    # Restrict the extra visibility to read-only discovery transactions. The
    # login_sessions policy independently checks the transaction's digest.
    op.execute("""CREATE POLICY own_memberships ON memberships FOR SELECT USING (
        nullif(current_setting('clipper.workspace_id', true), '') IS NULL
        AND user_id IN (SELECT user_id FROM login_sessions
                        WHERE revoked_at IS NULL AND expires_at > now())
    )""")
    op.execute("""CREATE POLICY own_workspaces ON workspaces FOR SELECT USING (
        nullif(current_setting('clipper.workspace_id', true), '') IS NULL
        AND id IN (SELECT workspace_id FROM memberships)
    )""")


def downgrade():
    raise RuntimeError("Stop the tenant service and retain session history.")
