# Tenant foundation runbook

## Reproduce locally

Use a new venv with requirements-tenant.txt and set CLIPPER_TEST_PG_BIN to the directory containing initdb, pg_ctl and postgres. Run `python -m pytest -q tests/tenant`. This creates and stops a new private cluster on loopback and does not accept a database URL. Tests use synthetic users, account IDs and media bytes. They do not use live OAuth.

## Integration boundaries

- The migration operator calls backend.tenant.database.migrate on an explicit PostgreSQL transaction in a dedicated empty database. Never point it at the legacy database. No automatic startup migration.
- Use distinct non-owner, non-superuser, non-BYPASSRLS roles without role management. The catalog reader only needs SELECT on memberships, accounts and login_sessions. The session writer needs SELECT on users, SELECT and INSERT on login_sessions and UPDATE only on revoked_at and updated_at. Keep the rehearsal role separate. Do not grant public schema creation, grant options or administrative credentials to the application.
- The trusted identity adapter must validate provider claims and MFA before calling issue_verified_session inside the writer transaction. No sign-in endpoint is exposed yet. No client-supplied identity headers. The private cookie lifetime is one hour. For logout call revoke_session and expire the cookie. Recheck current roles on every request. See [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
- Construct backend.tenant.api.create_app with a reader engine configured to hide SQL parameters. GET /api/v1/workspaces/{wid}/accounts accepts a UUID cursor and a page size from 1 to 100. Billing-only access is denied. Owners, administrators and publishers require MFA. Omit credentials, raw provider responses and session material from logs. This API is separate from the local dashboard.
- Run backend.tenant.snapshot.rehearse_import only against an authorized, checkpointed offline backup in a dedicated rehearsal workspace. Supply a frozen originals directory and an IANA timezone. Compare two manifests and reconcile all missing originals and skipped slots. No jobs, grants or licenses are created. Keep snapshots and manifests private.

## Failure and rollback

Check HTTP 401 for missing, revoked or expired sessions, 403 for insufficient privileges, 404 for unavailable workspaces and 503 for DB access failures. On failure stop the tenant reader, keep the local library separate and preserve the additive schema. Stop imports on drift and investigate against a new snapshot. Never replay external actions or roll back by deleting tenant history.
