# Windows development and deployment boundaries

From G:\Clipper, use Python 3.13, Node with npm, Chrome and ffprobe. On this workstation the verified virtual environment, small model and disposable PostgreSQL 17 tools already exist. For a new install create an isolated Python environment, install requirements-verification.txt and run npm ci separately under frontend and tests/browser. Never install dependencies over an active application.

## Start the local editor in a new sandbox

```powershell
Set-Location G:\Clipper
.\.tmp\gate1\env\Scripts\python.exe -m backend.sandbox
```

In a second terminal run the following commands.

```powershell
Set-Location G:\Clipper
npm.cmd --prefix frontend run dev
```

Use http://127.0.0.1:5173/ on loopback. Stop each process with Ctrl+C. Each backend run retains a fresh library under .tmp. No tenant OAuth, real account or cloud setup is needed.

## Reproduce tenant and provider simulations

```powershell
Set-Location G:\Clipper
$env:CLIPPER_TEST_PG_BIN=(Resolve-Path '.tmp/gate1/tools/node_modules/@embedded-postgres/windows-x64/native/bin').Path
$env:Path="$(Resolve-Path .tmp/gate1/tools/node_modules/@ffprobe-installer/win32-x64);$env:Path"
$env:CLIPPER_BROWSER_TESTS='1'
$env:CLIPPER_BENCHMARK='1'
npm.cmd --prefix frontend run build:tenant
.\.tmp\gate1\env\Scripts\python.exe -m pytest -q -s tests/tenant
```

Uses a fresh cluster. Three transfer threads, bounded two-thread FFmpeg tests, two separate 90-second drills. No uploads. The runtime worker accepts 1 to 32 slots. Set the limit independently by workload and host capacity. Keep rendering outside the publisher process.

## Configured hosted application

Provision a dedicated migrated PostgreSQL database through revision 0008, secret injection per [template](../config/tenant.env.example), separate reader and identity roles and a registered TLS origin per [tenant runbook](TENANT_RUNBOOK.md). Apply [distribution grants](../backend/delivery/operator.sql) to a new restricted clipper_distribution role. Never grant BYPASSRLS, owner rights or role management. The test fleet role is only for fixtures. New workspaces are stopped. Missing capacity means held. Only the project operator can provision the provider counter. No live upload worker is provided. See [external credentials](OAUTH_SETUP.md).

```powershell
npm.cmd --prefix frontend run build:tenant
.\.tmp\gate1\env\Scripts\python.exe -m uvicorn backend.tenant.serve:create_tenant_app --factory --host 127.0.0.1 --port 8100 --no-access-log
```

Place behind the configured same-origin HTTPS proxy. No startup migrations. The optional read worker uses CLIPPER_SYNC_DSN, Google settings and the wrapping key. After authorization run `python -m backend.delivery.runtime --workspace <UUID> --slots 2`. Require SELECT on workspaces, memberships, login_sessions, rehearsal_handoffs, accounts, deliveries, oauth_grants, workflow_jobs and dependencies, UPDATE on workflow_jobs, oauth_grants and accounts, INSERT on account_samples, workflow_events and workflow_outbox and SELECT(id) on workflow_events. Verify least privilege before staging.

## Operator intake

Use a private frozen folder containing render.mp4, license.bin and review.json. Export the required schema with `python -c "from backend.delivery.intake import Review; print(Review.model_json_schema())"`. Bind the workspace UUID, reviewer, source, SHA-256 hashes, signed-off flags, measured duration, score, estimated cost in micros, metadata and license terms. Store the underlying authorization and modification history. With an isolated PostgreSQL intake role granted only SELECT and INSERT on distribution_assets, run `python -m backend.delivery.intake --workspace <UUID> --frozen <private-input-folder> --store <separate-private-archive>`. Require a hard-link-capable filesystem with restricted access. Full H.264/AAC decode precedes admission. Failed reviews can leave preserved unreferenced objects. Enforce human review of all components. A hash alone cannot establish ownership.

## Gate 2 exclusions

Use review_exclusions(snapshot, manifest, decisions) in backend.tenant.inventory after inventory and before operator sign-off. Supply workspace and snapshot_sha256 plus tables keyed by every nonempty exclusion. Each entry requires count, reviewer, policy_ref and action retain_offline. No destructive action or transfer is supported. Preserve the decision separately. Counts and reviewer text do not authenticate the reviewer.

|Excluded records|Review required before release|
|---|---|
|app_settings, publishing_authorization|Isolate secrets and old consent. Require fresh configuration|
|activity_logs|Review audit retention and access|
|jobs, upload_sessions|Reconcile unfinished work without replay|
|analytics_metrics, learning_insights, youtube_intel|Verify provenance, provider terms and account mapping|
|discovery_items, highlights, scenes|Review rights and reproducibility before any new import|

Retain frozen copies privately pending approved disposition. Staging, managed keys, provider verification, cloud transport, retention approval, single-writer cutover, backups and rollback evidence remain release requirements.

## Frontend routes and verification

The local entry at http://127.0.0.1:5173/ opens the public film demo. Use http://127.0.0.1:5173/studio for the editor and /studio#shorts for the cut monitor. Alternatively build once with `npm.cmd --prefix frontend run build`, then start backend.sandbox and visit http://127.0.0.1:8000/. The sandbox checks for dist at startup. Do not expose the local editor on the public internet. For a separate hosted login link the only public build variable is VITE_WORKSPACE_ORIGIN, an operator-controlled HTTPS workspace URL. Leave it absent on this workstation. No secrets belong in it.

Use requirements-verification.txt to include psutil for optional CPU and RAM readings. Disk capacity uses the media volume. Apply the latest backend/delivery/operator.sql grants to the restricted role before enabling reports. See [browser verification](VISUAL_QA_REPORT.md).
