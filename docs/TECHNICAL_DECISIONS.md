# Engineering decisions

- Keep legacy SQLite for the local editor. No automatic production import or second active writer. PostgreSQL is a separate migration target.
- Set CLIPPER_ENV_FILE before importing backend.config for isolated runs. Tests clear developer settings, choose separate media and SQLite paths, and use offline local speech weights. Keep previously imported Settings references current on refresh.
- A file extension, user upload or license label cannot verify publication rights. New uploads start unverified. Legacy platform-only grants cannot establish destination-specific approval. Hold external transfers while preserving drafts, legacy adapter code and local Spotlight export. Reject scheduled writes explicitly until a due dispatcher exists.
- Use bounded per-session lock stripes for local upload writes and finalization. Validate indexes, exact lengths, coverage, dimensions and duration before moving a partial file. Restore it if database insertion fails. This assumes one local API process.
- Keep already tracked media intact. Ignore new storage artifacts, SQLite sidecars and TypeScript build state. Use an isolated frontend copy for builds.

## Separate PostgreSQL rehearsal

Use [Alembic's shared connection pattern](https://alembic.sqlalchemy.org/en/latest/cookbook.html#sharing-a-connection-across-one-or-more-programmatic-migration-commands) in an explicit transaction. Apply [PostgreSQL row policies](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) with forced RLS and transaction-local UUID context. Provision the runtime role separately with no ownership, superuser, role management or bypass rights. Never give it DDL, TRUNCATE or direct access to the global users table. Context narrows a trusted transaction and does not prove membership.

Use UUIDv5 keyed by workspace, type and legacy ID. Rehearse on a frozen backup with a separate originals directory. Compare persisted values, counts and file hashes before commit. Leave historical entries inert and unassigned because a platform slot may have changed owners. No secret fields are selected. On drift, roll back and reconcile a fresh snapshot. No destructive downgrade.
