# Tenant foundation runbook

## Reproduce locally

Use a new venv with requirements-tenant.txt and set CLIPPER_TEST_PG_BIN to the directory containing initdb, pg_ctl and postgres. Run `python -m pytest -q tests/tenant`. This creates and stops a new private cluster on loopback and does not accept a database URL. Tests use synthetic users, account IDs and media bytes. They do not use live OAuth.

## Integration boundaries

- The migration operator calls backend.tenant.database.migrate on an explicit PostgreSQL transaction in a dedicated empty database. Never point it at the legacy database. No automatic startup migration.
- Use distinct non-owner, non-superuser, non-BYPASSRLS roles without role management. The catalog reader needs SELECT on workspaces, memberships, accounts and login_sessions. The identity writer needs SELECT on users and memberships, SELECT and INSERT on login_sessions and login_requests, UPDATE(revoked_at, updated_at) on login_sessions and UPDATE(consumed_at) on login_requests. Rehearsal roles need SELECT on login_sessions for membership policies. Keep the rehearsal role separate. Do not grant public schema creation, grant options or administrative credentials to the application.
- The trusted identity adapter must validate provider claims and MFA before calling issue_verified_session inside the writer transaction. Use the configured OIDC routes only. No client-supplied identity headers. The private cookie lifetime is one hour. POST /auth/logout revokes the session and clears the cookies. Recheck current roles on every request. See [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
- Construct backend.tenant.api.create_app with a reader engine configured to hide SQL parameters. GET /api/v1/workspaces/{wid}/accounts accepts a UUID cursor and a page size from 1 to 100. Billing-only access is denied. Owners, administrators and publishers require MFA. Omit credentials, raw provider responses and session material from logs. This API is separate from the local dashboard.
- Run backend.tenant.snapshot.rehearse_import only against an authorized, checkpointed offline backup in a dedicated rehearsal workspace. Supply a frozen originals directory and an IANA timezone. Compare two manifests and reconcile all missing originals and skipped slots. No jobs, grants or licenses are created. Keep snapshots and manifests private.

## Failure and rollback

Check HTTP 401 for missing, revoked or expired sessions, 403 for insufficient privileges, 404 for unavailable workspaces and 503 for DB access failures. On failure stop the tenant reader, keep the local library separate and preserve the additive schema. Stop imports on drift and investigate against a new snapshot. Never replay external actions or roll back by deleting tenant history.

## Hosted application setup

Use only an authorized staging installation. Register the exact HTTPS callback CLIPPER_ORIGIN/auth/callback. Set CLIPPER_ORIGIN to a bare origin without trailing slash. Supply CLIPPER_OIDC_ISSUER, CLIPPER_OIDC_AUTHORIZATION_URL, CLIPPER_OIDC_TOKEN_URL, CLIPPER_OIDC_JWKS_URL, CLIPPER_OIDC_CLIENT_ID and CLIPPER_OIDC_CLIENT_SECRET from trusted provider metadata and a secret manager. Optionally set CLIPPER_OIDC_MFA_ACR to a provider-verified MFA assurance class. Require client_secret_basic, RS256, query-mode callback and S256. Never use frontend environment variables for secrets.

Set CLIPPER_READER_DSN and CLIPPER_IDENTITY_DSN to separate postgresql+psycopg URLs for the same migrated database. Provision users with exact issuer/subject pairs and workspace memberships. Build with `npm.cmd --prefix frontend run build:tenant`. Behind a same-origin TLS proxy use `python -m uvicorn backend.tenant.serve:create_tenant_app --factory --host 127.0.0.1 --no-access-log`. Suppress callback query strings and cookies at the proxy and telemetry layer. Rate-limit authentication and expire old login request records per approved retention policy. No jobs or database upgrades run at startup.

Open /workspaces/{workspace UUID} or enter the workspace ID on /. 303 redirects use fixed local paths. If login fails, check endpoint registration and membership before retry. Stop this separate service to roll back. Retain additive tables and revoke sessions as appropriate. See [local verification](verification/gate-2-login.md).

## Editor archive rehearsal

Only use an authorized checkpointed SQLite copy, frozen media tree and dedicated migrated rehearsal workspace. Keep the storage root private with originals, audio, clips, subtitles, longform, exports and thumbnails in their existing subdirectories. Require a separate writable private staging directory on a hard-link-capable filesystem. Use Python 3.13. Allow enough space for all distinct objects and a temporary copy of the largest file.

Use a restricted operator role with SELECT on workspaces, memberships and login_sessions and SELECT and INSERT on accounts, legacy_sources, legacy_publications, legacy_projects, legacy_assets, legacy_publication_projects and rehearsal_receipts. Do not give those insert permissions to the hosted reader.

```python
from backend.tenant.snapshot import verify_library
from backend.tenant.archive import check_archive

report = verify_library(engine, workspace_uuid, sqlite_copy, frozen_root, staging, iana_zone)
digest = report["manifest_key"].split("/")[1]
restored = check_archive(private_restore_directory, workspace_uuid, digest)
```

Supply operator-controlled Path arguments. Retain the returned manifest key separately before copying the staged workspace tree for the restore check. Compare counts, skipped_slots, missing_originals, missing_assets and unassigned_history to the offline inventory. The manifest contains historical identifiers. Never send it to clients or logs. Reconcile omissions before any cutover. No schedules, jobs, permissions or provider actions are activated. Stop on any mismatch. Preserve both trees and all provisional rows. Retry identical inputs after interruption or rehearse a corrected freeze in a separate workspace. For live recovery require a write freeze, delivery suspension, provider receipt reconciliation and confirmation of a single writer before resumption.

## Rehearsal report and final delta preview

Apply migration 0005 before upgrading the hosted reader or rehearsal operator. For the existing reader grant only these additional columns.

```sql
GRANT SELECT (workspace_id, recorded_at, sources, projects, assets, missing_assets,
              skipped_slots, unassigned_posts, paused_accounts)
ON rehearsal_receipts TO clipper_reader;
```

After two matching passes, GET /api/v1/workspaces/{wid}/rehearsal returns the recorded summary for owners and administrators with MFA. Expand Migration rehearsal under Accounts. A null result means no sealed receipt. Any missing asset, skipped account, paused account or unassigned post needs operator review. No report authorizes delivery. The reader has no need for object storage, manifest digests or legacy records.

To compare another authorized offline copy with a sealed workspace, retain the original PostgreSQL mappings and archive, then run the following in the operator environment with a fresh private candidate directory. Supply Path objects. Keep the returned dictionary private.

```python
from backend.tenant.delta import preview_delta

preview = preview_delta(engine, workspace_uuid, staging, new_sqlite_copy, new_frozen_root, candidate)
```

Review added, changed and removed IDs in each table under changes. Check missing_assets, skipped_slots and unassigned_history separately. A stable SQLite digest does not imply stable media. The candidate tree needs space for a full copy. On failure retain the old receipt and keep delivery suspended. To roll back the UI revert application readers and retain additive tables. No live writer switch or replay is performed.

## Import writer recovery

Migration 0006 expects the public schema, READ COMMITTED isolation, a restricted non-owner role and a transaction-local workspace. The operator needs SELECT and INSERT on rehearsal_receipts. Retain only the column grants described above for the hosted reader. Import errors 55000 indicate a sealed workspace or unsupported isolation. A workspace scope failure returns 42501. After a disconnect inspect the receipt and retained inputs. Retry only the same frozen rehearsal. Do not disable triggers to force a retry.

For a recovery drill provision an empty private PostgreSQL database with the same migrations and restricted roles. Provision the same workspace UUID. Keep delivery off. In a fresh archive directory call `verify_library(recovery_engine, workspace_uuid, sqlite_copy, frozen_root, recovery_stage, iana_zone, expected_manifest_sha256=digest)`. Compare its manifest and remote IDs with the original evidence. On a mismatch no new receipt is issued. Provisional rows and objects can remain. Quarantine that copy and preserve the last verified database. Never treat this test as authorization to switch the live editor or replay posts.

## Isolated handoff and rollback exercise

Use migration 0007 in a dedicated disposable database. Keep the source, scratch replica, staging and candidate directories private. The scratch replica contains a complete SQLite copy, including any sensitive fields. Use synthetic inputs only for this drill. Never launch Clipper against the replica. Use the restricted rehearsal operator and READ COMMITTED transactions. The operator needs SELECT and INSERT on rehearsal_handoffs and column UPDATE on phase, epoch, held_at, restored_at, evidence_sha256. Any native account writer now needs SELECT on rehearsal_handoffs and explicit workspace context. Hosted readers need no additional privilege.

1. Reproduce with `python -m pytest -q tests/tenant/test_handoff.py` using CLIPPER_TEST_PG_BIN. Prepare a new workspace with a verified archive and no native accounts.
2. Inside `frozen_replica(snapshot, new_replica_path)`, call `start_drill(engine, workspace, staging, replica, frozen_root, candidate)`. Verify the final delta, missing media and sealed receipt. A changed final input requires a new baseline. Never edit an existing receipt.
3. Call `probe_writer(engine, workspace, epoch)`. The PostgreSQL insert is rolled back. Confirm delivery_suspended stays true. Commit `suspend_drill(engine, workspace)` before attempting recovery.
4. Supply independent observations to `restore_drill(engine, workspace, staging, observations)` keyed by historical publication ID, with exact (provider, remote ID) pairs. No inference from platform slots. Any unknown state, duplicate reference, unmatched post, unexpected account or archive damage requires review. Never replay posts.
5. Only after success call `release_replica(engine, workspace, staging, replica)` inside the same scope. This releases the disposable copy only. On interruption preserve the guarded copy and receipts, suspend the PostgreSQL drill if still active and investigate. Use a new isolated workspace for another drill. Never remove the guard on an unresolved copy.

Review preview["inventory"] on the exact sealed SQLite copy. The six source counts include skipped social slots. The excluded counts cover settings, activity, authorization, uploads, jobs, analytics, learning, intelligence, discovery, highlights and scenes. Record a disposition for each nonempty exclusion before any authorized staging switch. An unknown table requires a schema review. A changed snapshot has no matching inventory until reverified.
