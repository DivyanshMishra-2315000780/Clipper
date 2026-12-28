# Runtime boundaries

Today the React dashboard reads the local FastAPI API. Uploads and resumable parts go to a private local directory. SQLite records jobs. Embedded threads run FFmpeg, Whisper, scene and shot analysis, subtitles and export. Existing local authorization remains necessary for the Spotlight bundle. Legacy remote publication is held.

Target a versioned workspace API with managed identity. PostgreSQL owns tenant state, events, outbox, account leases and receipts. Private object storage holds media. Dispatcher, delivery, sync and media workers have distinct permissions and capacity. No external transfer before policy validation. Keep isolated import rehearsal separate from API startup. See master sections 2, 3 and 8 for contracts and verification.

backend/tenant is an independent SQLAlchemy/Alembic boundary with workspace-scoped accounts, memberships, legacy_sources and legacy_publications. Only a controlled migration operator creates the schema. Run through a restricted role with an explicit trusted workspace. No startup hook or direct legacy writer.

The separate tenant application accepts a server-issued secure cookie, resolves membership and reads a paginated workspace-specific account list. A session writer role is separate from the account reader. User login on the tenant service requires a configured issuer and pre-provisioned memberships. The developer sandbox runs the existing local API and dashboard against a new private library.

The tenant build uses tenant.html and src/tenant with generated OpenAPI read types. Separate host-only cookies bind the short login flow and session. The reader enumerates only current memberships and rechecks role and MFA for workspace accounts. See [runbook](TENANT_RUNBOOK.md).

The editor archive path is an operator-only import. Project definitions, transcripts and referenced assets use a private workspace-specific object tree. PostgreSQL stores deterministic IDs and enforced source links. See [archive decision](adr/0002-frozen-library.md).

A restricted operator records one rehearsal_receipts row per isolated workspace. The tenant application exposes only summary counts and timestamp via an MFA-protected owner/administrator read. The operator-only change preview checks the restored baseline and stages the candidate independently. No hosted file route or write endpoint is involved.

The database guard serializes inserts targeting imported rows with the workspace receipt transaction. It excludes native accounts. Rebuilding a sealed catalog uses a fresh database and independently retained digest. This guard covers only the offline importer.

The offline handoff state is local to a verified rehearsal workspace. PostgreSQL fences trial account inserts while the SQLite replica is closed to application writes. Delivery is always suspended. The hosted API cannot start, release or change a drill.

New optional distribution engine uses [account-scoped jobs and delivery](PUBLISHING_ARCHITECTURE.md), a restricted third API role, operator-managed secret wrapping and private-only simulation. The HTTP process never launches workers.

The restricted distribution API uses backend/delivery/operator.sql. Registration belongs to the offline intake process with a separate archive. The browser never supplies QC flags. The account dashboard consumes typed, role-scoped operations snapshots.

## Creative application

The local public entry and /studio load separate Vite chunks. The unified local sandbox serves the built SPA if it exists at startup. The local resource API reports optional numeric counters without returning storage paths. The separate hosted app uses the existing OIDC service. Shared typography and original SVG have no account access. The public demo has no library fetches. See [frontend architecture](FRONTEND_ARCHITECTURE.md).
