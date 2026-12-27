"""Short-lived, revocable sessions for already verified identities."""
from alembic import op

revision = "0002_sessions"
down_revision = "0001_workspaces"


def upgrade():
    op.execute("""CREATE TABLE login_sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id),
        token_digest bytea NOT NULL UNIQUE CHECK (octet_length(token_digest) = 32),
        mfa_verified boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
        revoked_at timestamptz
    )""")
    op.execute("CREATE INDEX login_sessions_user ON login_sessions(user_id)")
    op.execute("CREATE INDEX login_sessions_expiry ON login_sessions(expires_at)")
    op.execute("ALTER TABLE login_sessions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE login_sessions FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY session_lookup ON login_sessions FOR SELECT USING (
        token_digest = decode(nullif(current_setting('clipper.session_digest', true), ''), 'hex')
    )""")
    op.execute("""CREATE POLICY session_issue ON login_sessions FOR INSERT WITH CHECK (
        token_digest = decode(nullif(current_setting('clipper.session_digest', true), ''), 'hex')
    )""")
    op.execute("""CREATE POLICY session_revoke ON login_sessions FOR UPDATE USING (
        token_digest = decode(nullif(current_setting('clipper.session_digest', true), ''), 'hex')
    )""")


def downgrade():
    raise RuntimeError("Roll back the application. Keep the session audit trail.")
