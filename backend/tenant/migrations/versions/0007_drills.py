"""Offline handoff controls. These records can never authorize delivery."""
from alembic import op

revision = "0007_drills"
down_revision = "0006_import_guard"


def upgrade():
    op.execute("""CREATE TABLE rehearsal_handoffs (
        workspace_id uuid PRIMARY KEY REFERENCES rehearsal_receipts(workspace_id),
        phase text NOT NULL CHECK (phase IN ('postgres','reconciling','restored')),
        epoch uuid NOT NULL DEFAULT gen_random_uuid(),
        delivery_suspended boolean NOT NULL DEFAULT true CHECK (delivery_suspended),
        delta_sha256 text NOT NULL CHECK (delta_sha256 ~ '^[0-9a-f]{64}$'),
        evidence_sha256 text CHECK (evidence_sha256 ~ '^[0-9a-f]{64}$'),
        started_at timestamptz NOT NULL DEFAULT now(),
        held_at timestamptz, restored_at timestamptz,
        CHECK ((phase = 'postgres') = (held_at IS NULL)),
        CHECK ((phase = 'restored') = (restored_at IS NOT NULL)),
        CHECK ((phase = 'restored') = (evidence_sha256 IS NOT NULL))
    )""")
    op.execute("ALTER TABLE rehearsal_handoffs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rehearsal_handoffs FORCE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY workspace_only ON rehearsal_handoffs USING (
        workspace_id = nullif(current_setting('clipper.workspace_id', true), '')::uuid
    )""")
    op.execute("""CREATE FUNCTION public.guard_drill_writer() RETURNS trigger
        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = pg_catalog AS $$
        DECLARE current_drill public.rehearsal_handoffs%ROWTYPE;
        BEGIN
            IF NEW.workspace_id IS DISTINCT FROM
               nullif(current_setting('clipper.workspace_id', true), '')::uuid THEN
                RAISE EXCEPTION 'Wrong workspace' USING ERRCODE = '42501';
            END IF;
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Account insert requires READ COMMITTED' USING ERRCODE = '55000';
            END IF;
            PERFORM pg_advisory_xact_lock_shared(hashtextextended(NEW.workspace_id::text, 0));
            SELECT * INTO current_drill FROM public.rehearsal_handoffs WHERE workspace_id = NEW.workspace_id;
            IF FOUND AND (current_drill.phase <> 'postgres' OR current_drill.epoch::text IS DISTINCT FROM
                          current_setting('clipper.rehearsal_epoch', true)
                          OR NOT NEW.paused OR NEW.state <> 'reconnect_required') THEN
                RAISE EXCEPTION 'Rehearsal writer fenced' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER guard_drill_writer BEFORE INSERT ON accounts
                  FOR EACH ROW WHEN (NEW.legacy_id IS NULL)
                  EXECUTE FUNCTION public.guard_drill_writer()""")


def downgrade():
    raise RuntimeError("Retain handoff history and keep delivery suspended.")
