"""Workspace distribution, credentials, rights and durable queues."""

from alembic import op

revision = "0008_distribution"
down_revision = "0007_drills"


def table(name, fields):
    op.execute(f"""CREATE TABLE {name} (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        workspace_id uuid NOT NULL REFERENCES workspaces(id),
        created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE(workspace_id,id), {fields})""")
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY workspace_only ON {name} USING
        (workspace_id=nullif(current_setting('clipper.workspace_id',true),'')::uuid)""")


def upgrade():
    op.execute(
        "ALTER TABLE workspaces ADD COLUMN stopped boolean NOT NULL DEFAULT true, "
        "ADD COLUMN timezone text NOT NULL DEFAULT 'Asia/Kolkata'"
    )
    table(
        "oauth_grants",
        """
        provider text NOT NULL, subject text NOT NULL, scopes text[] NOT NULL,
        vault bytea, expires_at timestamptz NOT NULL, revoked_at timestamptz,
        version int NOT NULL DEFAULT 1, refreshing_until timestamptz, UNIQUE(workspace_id,provider,id)
    """,
    )
    table(
        "oauth_flows",
        """
        actor uuid NOT NULL REFERENCES users(id), provider text NOT NULL,
        state_digest bytea UNIQUE NOT NULL, session_digest bytea NOT NULL,
        verifier bytea NOT NULL, redirect_uri text NOT NULL, reconnect_id uuid,
        expires_at timestamptz NOT NULL, consumed_at timestamptz,
        FOREIGN KEY(workspace_id,reconnect_id) REFERENCES accounts(workspace_id,id)
    """,
    )
    op.execute("""ALTER TABLE accounts ADD COLUMN grant_id uuid, ADD COLUMN avatar text,
        ADD COLUMN last_sync timestamptz, ADD COLUMN last_claim timestamptz,
        ADD COLUMN blocked_until timestamptz, ADD COLUMN error_code text,
        ADD COLUMN rule_version int NOT NULL DEFAULT 1, ADD COLUMN rules jsonb NOT NULL DEFAULT '{}',
        ADD FOREIGN KEY(workspace_id,provider,grant_id) REFERENCES oauth_grants(workspace_id,provider,id)""")
    op.execute("CREATE INDEX account_grant ON accounts(workspace_id,grant_id)")
    table(
        "distribution_assets",
        """
        fingerprint text NOT NULL CHECK(fingerprint ~ '^[a-f0-9]{64}$'),
        source_ref text NOT NULL, metadata jsonb NOT NULL, rights jsonb NOT NULL,
        expires_at timestamptz NOT NULL, revoked_at timestamptz,
        ready boolean NOT NULL DEFAULT false, qc boolean NOT NULL DEFAULT false,
        size_bytes bigint NOT NULL CHECK(size_bytes>0), UNIQUE(workspace_id,fingerprint)
    """,
    )
    table(
        "workflow_jobs",
        """
        kind text NOT NULL CHECK(kind IN ('discovery','ingest','transcribe','analysis','render','publish','sync','schedule')),
        target uuid NOT NULL, account_id uuid, input_version int NOT NULL DEFAULT 1,
        idem text NOT NULL, priority int NOT NULL DEFAULT 0, due_at timestamptz NOT NULL,
        run_at timestamptz NOT NULL, status text NOT NULL CHECK(status IN
        ('draft','awaiting_approval','scheduled','claimed','transferring','processing','confirmed','published',
         'retry_wait','failed','held','unknown','cancelled','export_ready','completed','dead_letter')),
        attempt int NOT NULL DEFAULT 0, fence bigint NOT NULL DEFAULT 0, lease_until timestamptz,
        progress int NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100), reason text,
        FOREIGN KEY(workspace_id,account_id) REFERENCES accounts(workspace_id,id),
        UNIQUE(workspace_id,kind,idem), UNIQUE(workspace_id,account_id,id),
        CHECK(kind <> 'publish' OR account_id IS NOT NULL)
    """,
    )
    op.execute("""CREATE UNIQUE INDEX one_transfer ON workflow_jobs(workspace_id,account_id)
        WHERE kind='publish' AND status IN ('claimed','transferring','processing')""")
    op.execute("""CREATE INDEX workflow_due ON workflow_jobs(workspace_id,kind,run_at,due_at)
        WHERE status IN ('scheduled','retry_wait')""")
    op.execute(
        "CREATE INDEX workflow_lease ON workflow_jobs(workspace_id,kind,lease_until) WHERE lease_until IS NOT NULL"
    )
    table(
        "dependencies",
        """
        job_id uuid NOT NULL, parent_id uuid NOT NULL, CHECK(job_id<>parent_id),
        FOREIGN KEY(workspace_id,job_id) REFERENCES workflow_jobs(workspace_id,id),
        FOREIGN KEY(workspace_id,parent_id) REFERENCES workflow_jobs(workspace_id,id),
        UNIQUE(workspace_id,job_id,parent_id)
    """,
    )
    table(
        "deliveries",
        """
        account_id uuid NOT NULL, asset_id uuid NOT NULL, occurrence_key text NOT NULL,
        timezone text NOT NULL, rule_version int NOT NULL, grant_id uuid, visibility text NOT NULL,
        approval_hash text, approved_by uuid REFERENCES users(id), approval_until timestamptz,
        cost_micros bigint NOT NULL CHECK(cost_micros>=0), remote_id text, actual_visibility text,
        session_ref bytea, committed_bytes bigint NOT NULL DEFAULT 0, receipt jsonb,
        FOREIGN KEY(workspace_id,account_id,id) REFERENCES workflow_jobs(workspace_id,account_id,id),
        FOREIGN KEY(workspace_id,asset_id) REFERENCES distribution_assets(workspace_id,id),
        FOREIGN KEY(workspace_id,grant_id) REFERENCES oauth_grants(workspace_id,id),
        UNIQUE(workspace_id,account_id,occurrence_key), UNIQUE(workspace_id,account_id,remote_id)
    """,
    )
    op.execute("CREATE INDEX delivery_asset ON deliveries(workspace_id,asset_id)")
    table(
        "workflow_events",
        """
        job_id uuid NOT NULL, ordinal int NOT NULL, status text NOT NULL,
        reason text, fence bigint NOT NULL, FOREIGN KEY(workspace_id,job_id) REFERENCES workflow_jobs(workspace_id,id)
    """,
    )
    op.execute("CREATE INDEX event_history ON workflow_events(workspace_id,job_id,created_at)")
    table(
        "workflow_outbox",
        """
        event_id uuid NOT NULL, job_id uuid NOT NULL, kind text NOT NULL, sent_at timestamptz, claim_until timestamptz, claim_id uuid,
        FOREIGN KEY(workspace_id,event_id) REFERENCES workflow_events(workspace_id,id),
        FOREIGN KEY(workspace_id,job_id) REFERENCES workflow_jobs(workspace_id,id)
    """,
    )
    op.execute(
        "CREATE INDEX outbox_pending ON workflow_outbox(workspace_id,created_at) WHERE sent_at IS NULL"
    )
    op.execute("""CREATE FUNCTION public.workflow_event() RETURNS trigger LANGUAGE plpgsql
        SECURITY INVOKER SET search_path=pg_catalog AS $$
        DECLARE event uuid;
        BEGIN
            IF TG_OP='INSERT' OR NEW.status IS DISTINCT FROM OLD.status OR NEW.due_at IS DISTINCT FROM OLD.due_at THEN
                INSERT INTO public.workflow_events(workspace_id,job_id,ordinal,status,reason,fence)
                VALUES(NEW.workspace_id,NEW.id,NEW.attempt,NEW.status,NEW.reason,NEW.fence) RETURNING id INTO event;
                INSERT INTO public.workflow_outbox(workspace_id,event_id,job_id,kind)
                VALUES(NEW.workspace_id,event,NEW.id,NEW.kind);
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER record_workflow AFTER INSERT OR UPDATE ON workflow_jobs
                  FOR EACH ROW EXECUTE FUNCTION public.workflow_event()""")
    table(
        "operator_events",
        """
        actor uuid REFERENCES users(id), action text NOT NULL, target uuid, request_id text,
        digest text, result jsonb, UNIQUE(workspace_id,actor,request_id)
    """,
    )
    table(
        "account_samples",
        """
        account_id uuid NOT NULL, remote_id text NOT NULL, observed_at timestamptz NOT NULL,
        counters jsonb NOT NULL, FOREIGN KEY(workspace_id,account_id) REFERENCES accounts(workspace_id,id),
        UNIQUE(workspace_id,account_id,remote_id,observed_at)
    """,
    )
    table(
        "account_revenue",
        """
        account_id uuid NOT NULL, statement_key text NOT NULL, currency char(3) NOT NULL,
        amount numeric(20,6) NOT NULL, period date NOT NULL, revision int NOT NULL,
        kind text NOT NULL CHECK(kind IN ('estimate','settlement','adjustment')),
        FOREIGN KEY(workspace_id,account_id) REFERENCES accounts(workspace_id,id),
        UNIQUE(workspace_id,account_id,statement_key,revision)
    """,
    )
    op.execute("CREATE INDEX flow_expiry ON oauth_flows(expires_at)")
    op.execute("CREATE INDEX flow_actor ON oauth_flows(workspace_id,actor)")
    op.execute("CREATE INDEX flow_target ON oauth_flows(workspace_id,reconnect_id)")
    op.execute("CREATE INDEX dependency_parent ON dependencies(workspace_id,parent_id)")
    op.execute("CREATE INDEX outbox_job ON workflow_outbox(workspace_id,job_id)")
    op.execute("CREATE INDEX outbox_event ON workflow_outbox(workspace_id,event_id)")
    op.execute("CREATE INDEX delivery_grant ON deliveries(workspace_id,grant_id)")
    op.execute("CREATE INDEX delivery_approver ON deliveries(approved_by)")
    # Shared project capacity. Only the operator provisions project rows.
    op.execute("""CREATE TABLE provider_capacity (
        provider text PRIMARY KEY, ceiling int NOT NULL CHECK(ceiling>0), used int NOT NULL DEFAULT 0,
        reset_at timestamptz NOT NULL, stopped boolean NOT NULL DEFAULT true)""")


def downgrade():
    raise RuntimeError("Suspend dispatch and keep the workflow and receipt history.")
