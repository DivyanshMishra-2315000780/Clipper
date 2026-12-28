"""Serialize restricted rehearsal inserts with the transaction that seals their workspace."""
from alembic import op

revision = "0006_import_guard"
down_revision = "0005_receipts"


def upgrade():
    op.execute("""CREATE FUNCTION public.guard_legacy_insert() RETURNS trigger
        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = pg_catalog AS $$
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'Import requires READ COMMITTED' USING ERRCODE = '55000';
            END IF;
            IF NEW.workspace_id IS DISTINCT FROM
               nullif(current_setting('clipper.workspace_id', true), '')::uuid THEN
                RAISE EXCEPTION 'Wrong workspace' USING ERRCODE = '42501';
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(NEW.workspace_id::text, 0));
            IF EXISTS (SELECT FROM public.rehearsal_receipts WHERE workspace_id = NEW.workspace_id) THEN
                RAISE EXCEPTION 'Rehearsal already sealed' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END $$""")
    for table in ("accounts", "legacy_sources", "legacy_publications", "legacy_projects",
                  "legacy_assets", "legacy_publication_projects", "rehearsal_receipts"):
        # Native accounts have no legacy ID. Normal account onboarding is independent.
        condition = "WHEN (NEW.legacy_id IS NOT NULL)" if table == "accounts" else ""
        op.execute(f"""CREATE TRIGGER guard_legacy_insert BEFORE INSERT ON {table}
                    FOR EACH ROW {condition} EXECUTE FUNCTION public.guard_legacy_insert()""")


def downgrade():
    raise RuntimeError("Keep sealed rehearsal catalogs protected and stop import workers.")
