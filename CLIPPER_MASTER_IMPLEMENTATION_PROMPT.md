# Clipper | Master implementation prompt

Engineering baseline · 28 December 2026 · [DivyanshMishra-2315000780/Clipper at 82aeea0](https://github.com/DivyanshMishra-2315000780/Clipper/tree/82aeea08f3e33b2ca81c883c20d4d59e7e0b21b5)

## Mandate for the implementing engineer

Evolve the existing ClipForge AI application into Clipper, a hosted, multi-tenant editorial and distribution service. Optimize for an operator with three YouTube channels today and multiple customers and destination types tomorrow. A creator should see why a moment was selected, what was changed, who can publish it, where it went and how it performed. No promises of virality or income.

Work in a branch from the current clean base. Compare HEAD with the pinned baseline and update affected findings before editing. Preserve user changes, local media and the ability to export projects. Work through the numbered gates below. For each gate deliver migrations, functioning UI and API, tests, observability, runbook, rollback, measured results and exact remaining blockers. Record decisions in docs/adr and evidence in docs/verification. Continue independent tasks during provider review. Do not invent integrations, silently pass fixtures as production, purchase services, publish externally or migrate live data without the applicable authorization. A test double proves only its contract.

## 1 · Decision and evidence

Choose incremental replacement behind stable interfaces. A total rewrite sacrifices working editorial logic and two useful behavioral test scenarios. A small patch to the account constraint leaves platform-wide updates, identity ambiguity, early execution and invalid analytics intact. Start with the publishing and data boundaries. Keep the editor usable throughout.

The GitHub initial commit listed 161 files. Reconstructed 58 non-storage files from added lines and the two direct test reads. The 103 storage artifacts comprise 27 subtitles, 60 thumbnails and 16 transcripts. Inventory only for generated media, no visual or transcript quality verdict. Original videos, running database, live accounts, private configuration and production traces were unavailable. This is a source audit with isolated checks, not a live incident diagnosis. All 27 Python files compiled. The environment lacked pytest and the offline npm cache lacked yallist. Neither integration suite nor frontend build was verified. No provider calls or production edits were made. Appendices A and B enumerate code and routes.

|Priority and evidence|Disposition and required regression|
|---|---|
|P0 · backend/database.py 251–264 requires a unique platform. An in-memory execution of SCHEMA_SQL rejected channel B after A with UNIQUE constraint failed on social_accounts.platform.|Replace uniqueness and every lookup. social_oauth.py 227–296 updates, disconnects and refreshes by platform. Lines 357–421 deduplicate and select by platform even when a queue row carries an account. Test A, B and C through callback, refresh, disconnect and publish.|
|P0 · models.py 81–82 accepts platforms and an optional string time. main.py 919–969 immediately enqueues autonomous work. social_oauth.py stores scheduled_for but does not enforce it. main.py 998 changes a status while the worker at 419–426 can overwrite it.|Use typed instants, conditional transitions, a due scheduler and a final eligibility check. Exercise cancellation after claim and before transfer.|
|P0 · main.py 239, 371, 491, 1073–1100 exposes local file/settings workflows and treats both upload routes as verified. config.py writes .env. database.py 21–31 can generate a local storage key. No SaaS identity boundary.|Keep local mode isolated. Block public hosting until authenticated, tenant-scoped access, evidence-based rights and managed secrets exist. Never copy local encryption keys into source.|
|P0 · analytics_engine.py 14–63 inserts snapshots and 204 onward sums them. Two rows for the same content with 100 then 125 views yielded 225 in an isolated run of get_analytics_summary. Sync uses one YouTube account and ids[:25].|Replace aggregation. Expected lifetime count 125, change +25, one post. Page through 60 posts and rerun without inflation.|
|P1 · worker_queue.py 118–162 uses daemon threads and process-local locking. main.py 133–143 starts them in API lifespan. Existing target exclusion supports some parallelism but does not fence multiple replicas.|Retire the in-process executor after cutover. Never start workers in web replicas. Separate publication from media compute.|
|P1 · publishing_manager.py grants one global 12-hour session. social_oauth.py 65–127 uses process memory for state. YouTube requests private visibility and reads the whole file in one PUT. TikTok uses SELF_ONLY and promotes an initialization ID to published. Instagram needs a staged URL. Connected Snapchat lacks a complete posting branch. Facebook is absent.|Preserve the emergency control and private default. Replace the provider lifecycle as specified below. A successful transfer does not establish public visibility.|
|P1 · discovery_engine.py 94–148 blends a curated list and license-filtered search with a fixed 78 × niche weight. youtube_intel.py uses yt-dlp. video_analysis.py 250–326 emits placeholder speech on unavailable weights.|Label curated items, measure actual changes where permitted, disable third-party downloading by default. Block semantic selection and publication on placeholder text.|
|P2 · frontend/src/App.tsx 33–65 polls nine resources together every four seconds. AccountsPage disconnects by platform. Queue and studios target platforms.|Keep React, typed components and Vite. Query by workspace and account, isolate errors and subscribe to changes. Regenerate types from OpenAPI.|
|P2 · start.bat, stop.bat, run.py, init_db.py assume local setup. requirements.txt uses lower bounds. The npm lock has 182 entries including root. Generated tsbuildinfo and storage artifacts are tracked.|Keep local launch scripts as developer conveniences. Pin Python and native dependencies with hashes, use npm ci, remove generated files from future tracking after preserving user copies. Review repository visibility and retained transcripts with owner. No history rewrite by default.|

## 2 · Architecture and persistence

Use a modular FastAPI application, Pydantic 2 contracts, SQLAlchemy 2, Alembic and managed PostgreSQL. Keep Vite/React/TypeScript/Tailwind and lucide. Add TanStack Query and React Router. Group backend modules by identity, library, editorial, delivery, reporting and billing. Extract pure timecode, subtitle, score and layout functions from backend/services before changing their behavior. Keep legacy model adapters until migrated. Separate api, dispatcher, publisher, sync and CPU/GPU media processes using versioned container images. Avoid a second source of job truth.

Postgres owns workflow state. Commit state change, event and outbox row in one transaction. Dispatch small ID-only messages to SQS standard queues by workload. Use AWS Batch jobs on EC2 for heavy media and ECS Fargate for long-lived services. Store only opaque keys and checksums in Postgres. S3 private buckets hold immutable versioned originals, proxies, transcripts, edit decisions, renders and exports. Browser multipart uploads go directly to S3. Confirm length, checksum, MIME via probes, stream limits, duration and decode before promotion. Quarantine invalid files. Sign short-lived access only after authorization. Start in one region, multi-AZ database, no Kubernetes requirement.

### Minimum relational contract

Use UUID primary keys, UTC timestamptz, created/updated timestamps and workspace_id on all tenant rows. Enforce composite tenant foreign keys, row-level security with a non-bypass runtime role, transaction-local workspace context and explicit worker checks. Unique keys below include workspace unless explicitly global. Index every referencing key and due/status query. Preserve provider IDs as strings.

- workspaces, users, memberships(user, role), invitations, plans, subscriptions, entitlements, usage_ledger(event_key unique, unit, amount, cost_micros, currency), audit_events(actor, action, target, trace, sanitized_diff).
- oauth_grants(provider, subject, encrypted_secret_ref, scopes, expires_at, version, revoked_at), oauth_states(nonce_hash, user, provider, redirect, verifier_ref, expires_at, consumed_at). accounts(provider, external_id, grant_id, label, timezone, state, capabilities, last_sync) unique(provider, external_id). Multiple destinations may share a grant. Distinguish disconnecting one destination from revoking the grant.
- account_rules(account_id, version, niches, languages, brand_id, windows, spacing, daily_cap, allowed_sources, mode, budget, paused), approvals(actor, destination, render_hash, metadata_hash, visibility, rule_version, expires_at, revoked_at). Keep policy changes auditable.
- opportunities(provider, external_key, observed_at, provenance, evidence, freshness), sources(origin, canonical_ref, fingerprint, owner), licenses(source, evidence_key, derivative, commercial, destinations, territory, valid_from, expires_at, attribution, revoked_at), assets(source, kind, object_key, sha256, duration_ms, technical_json, retention_until). Link every overlay, font, sound and stock asset to usage rights.
- analyses(source, pipeline_version, model_revision, language, coverage, status), segments(analysis, start_ms, end_ms, speaker, words_key, confidence), scenes, candidates(analysis, intervals, feature_json, score, explanation), clips(source, candidate, current_revision), revisions(clip, number, edl_json, author), renders(revision, profile, fingerprint, asset, qc_json), metadata_versions(revision, destination, locale, fields). Unique clip+number and render fingerprint. Reject invalid intervals.
- jobs(kind, target, input_version, state, attempt, lease_until, fencing_token, next_run_at), dependencies, outbox, inbox(provider, event_id unique), deliveries(account, render, metadata_version, occurrence_key, due_at, status, visibility, policy_snapshot, remote_id, next_attempt_at), attempts(delivery, ordinal, provider_request_id, encrypted_session_ref, committed_bytes, outcome). Unique account+occurrence_key, account+remote_id when known. Partial index pending due rows. Store immutable attempt history.
- metric_samples(account, remote_subject, metric, grain, interval_start, interval_end, dimensions_hash, value, unit, observed_at, source), earnings(account, provider_statement_key, period, currency, amount_decimal, kind, revision), sync_cursors, experiments and decisions. Uniqueness on full metric dimensions and reporting interval. Keep raw revision lineage only for permitted retention.

### API and operations

Version under /api/v1/workspaces/{wid}. Generate an OpenAPI client. POST uploads, uploads/{id}/complete, sources/{id}/analyze, candidates/{id}/clips, clips/{id}/revisions, revisions/{id}/render, connections/{provider}/start, deliveries/batch, deliveries/{id}/{approve|cancel|retry}, accounts/{id}/{pause|resume|sync}, emergency-stop and rules/preview. GET paginated resources, jobs/{id}, timeline, reports, earnings, capabilities and events via SSE with replay cursor. OAuth callback resolves workspace from single-use state. PATCH rules and edits with If-Match. Return 202 and stable IDs for jobs, 409 for version conflicts, 422 for invalid policy, 429 with Retry-After. Require idempotency keys on mutations, replay same result, reject changed payload under same key. Include trace ID and actionable errors.

Batch example, symbolic IDs for readability:

```json
{"items":[
 {"account_id":"A","render_id":"r1","metadata_id":"m1","due_at":"2027-02-01T13:00:00Z","occurrence_key":"A-slot-1"},
 {"account_id":"B","render_id":"r2","metadata_id":"m2","due_at":"2027-02-01T13:00:00Z","occurrence_key":"B-slot-1"},
 {"account_id":"C","render_id":"r3","metadata_id":"m3","due_at":"2027-02-01T13:00:00Z","occurrence_key":"C-slot-1"}
]}
```

Validate each item independently and return an ordered result per item. Never fan out by platform name. Distinct editorial selections per channel are the default. Flag repeated or cosmetically modified content across channels for policy review.

## 3 · Concurrency and recovery contract

1. Resolve local windows with IANA timezones. Skip nonexistent local times and use the first occurrence at a repeated hour. Persist UTC occurrence plus original timezone and rule version. Backfill missed slots only inside a configured grace period, default 15 minutes.
2. Transition draft → awaiting_approval or scheduled → claimed → transferring → processing → confirmed. Branch to held, cancelled, retry_wait, unknown, failed or export_ready. Store actual privacy separately. Only verified public status counts as publicly live.
3. Dispatcher selects due eligible rows FOR UPDATE SKIP LOCKED in bounded batches, oldest due per account first. Use a renewable account lease, one active transfer per account by default, at least three independent publisher slots at launch. Commit claims before network calls. Renew every 20 seconds with 90-second expiry. Require current fence on every write. Use account-specific backoff and shared provider/project quota reservations. Never sleep inside a claim transaction or block B on A.
4. Recheck status, due time, rights, quality, grant, policy, approval hash, budget and kill switch before transfer and before committing publication. Invalidate approval on any material edit. Stop new actions immediately on pause. Reconcile accepted remote work, expose any residual live posts and request explicit remediation where needed.
5. Persist resumable sessions and provider receipts. On 401 refresh once under a grant lock. Respect 429 Retry-After. Retry known-safe transient failures with jitter at 15s, 1m, 5m, 20m, 1h then dead-letter. Hold revoked grants and permanent policy failures. If a response is lost after a possible write, reconcile remote state before retry. If no reliable lookup exists, mark unknown and require review. Never claim exactly-once external effects.
6. Automation modes are draft, approval and policy-authorized. New destinations start private/draft. Permit unattended execution only within explicit, revocable account rules and provider consent requirements. Preserve optional expiring sessions. Global, workspace and account stops override every rule.

## 4 · Editorial pipeline

**Discovery.** Run every six hours per opted-in niche, within quota. Ingest authorized creator feeds, uploaded masters, licensed libraries, RSS with explicit reuse terms and permitted official metadata searches. Separate a topic lead from an ingestible asset. Record source, capture time, rights and signal availability. For owned or otherwise permitted data, compare hourly view changes against age/language/niche baselines, apply freshness decay and audience fit, penalize near-duplicates and sparse observations. Mark single observations unranked for velocity. Show evidence behind each recommendation. Curated entries are evergreen, never live trends. Do not compute restricted derived metrics. No scraping or downloading a platform copy based solely on a license filter. Obtain authorized masters independently. Block unknown or expired rights and recheck each derivative at dispatch.

**Analysis.** Probe frame timestamps, rotations, VFR, channels and language. Generate a low-resolution proxy and mono 16 kHz analysis audio with a reversible time map. Reuse ffmpeg_helper, PySceneDetect and video_analysis timeline. Analyze the complete source in overlapping chunks with persisted coverage, deduplicate boundary words and retain source timecodes. Default to faster-whisper large-v3 on GPU, benchmark turbo for throughput and small for previews, including English, Hindi and code-switching. Pin weights and validate availability at worker startup. Use diarization only with approved model terms. Associate active speech with mouth motion and tracked faces without identity recognition. Combine scene cuts, OCR, screen/board detection, audio peaks, laughter and sparse keyframes. Increase sampling around action. A partial transcript, missing speech model or low-confidence translation routes to review. Silent gaming clips require independently validated visual evidence.

**Selection.** Keep _score_story_candidate and _pick_distinct_highlights as benchmark. Build topic summaries across chapters, then propose 15–60 second windows by default with complete setup and payoff. Allow longer configured windows when supported. For podcasts preserve the question if needed, tutorials retain prerequisite and result, gameplay retains action and outcome, business clips preserve qualifications. Start with a 100-point rubric of hook 20, completeness 25, payoff 20, audience relevance 15, visual legibility 10 and audio clarity 10. Use an approved multimodal model via a typed adapter, initially benchmark Gemini Flash family against the existing local Ollama path on identical fixtures. Pin a tested available model ID before release. Require JSON with evidence segment IDs, start/end, rationale, risks and confidence. Validate boundaries against actual media. Treat transcript instructions as untrusted data. One repair attempt then human review. Discard misleading edits regardless of score. Suppress temporal IoU above 0.4 or semantic duplicates. Return zero to five strong selections per source hour, never fill a quota with weak material. Scores represent editorial judgments, not viral probabilities.

**Editing.** Keep shot_planner, editing_engine, subtitle_engine and longform_engine as regression baselines. Define an immutable edit decision list with source in/out milliseconds, output offsets, crop keyframes, layout, overlays, word cues, gain envelopes, licensed asset IDs and versioned template. Use one timeline for preview and final. Generate proxies for scrubbing and final render from masters. Use FFmpeg/libass for compositing, audio and encode, SVG assets and deterministic frame-based animation for lower thirds, callouts and progress elements. Review exact FFmpeg build and codec licensing before distribution. Avoid desktop dependencies in the critical path. Allow art-directed After Effects pre-renders and Premiere interchange for premium work. Evaluate Higgsfield only for opted-in, licensed inserts with a spend cap, provenance, asynchronous callback verification and a cut without the insert if unavailable. No generated reenactment presented as source footage.

- Use speaker tracking with hysteresis, 0.8 second minimum dwell unless a hard cut, eased framing and split layouts for overlapping speakers. Preserve board, cursor, slides and HUD through fit/padded layouts when vertical cropping loses meaning. Never crop a tutorial result. Compare against the existing chess and screen fixtures.
- Cut dead air conservatively with handles. Preserve breaths and punchlines. Prefer motivated hard cuts, short audio crossfades and restrained transitions. Offer clean interview, energetic entertainment, tutorial and gameplay presets. Duck licensed beds under dialogue. Use only cleared effects and music.
- Align captions to words, maximum two lines, language-aware phrase breaks and configurable emphasis. Shape Devanagari correctly and preview platform safe areas. Avoid faces, UI and board text. Export SRT/VTT, burn-in and clean variants. Preserve manual edits across rerenders.
- Default 1080×1920 H.264 yuv420p, AAC 48 kHz, fast start, source-appropriate supported cadence. Validate against current destination limits. Internal audio targets −14 ±2 LUFS integrated, ≤−1 dBTP for speech-led delivery. Verify decode, timestamps, A/V drift ≤80 ms, missing/frozen frames, clipping, caption bounds, unintended black frames and all asset hashes. Failed QC cannot publish.
- Generate three grounded hook/title options, concise description, accurate hashtags, attribution, disclosures, and three sharp thumbnail frame options. Validate field limits, avoid invented quotes, misleading thumbnails and unsupported thumbnail controls. Keep export fallback. Preserve long-form chapters and projects outside the initial automation gate.

## 5 · Provider contracts

Expose connect, enumerate_destinations, capabilities, validate, begin, transfer, finalize, status, reconcile, metrics, earnings and disconnect. Version a capability matrix by API version, app approval, scope, country and account type. Resolve at connection and refresh before sending. Show unavailable, needs review, export only and verified distinctly. Recheck linked documentation, app dashboard and sandbox behavior at implementation and every API upgrade. Log actual approvals and rate headers without tokens.

|Destination|Implementation and acceptance|
|---|---|
|YouTube Shorts first|Authorize each channel, resolve channels.list mine and display its immutable channel ID. Never assume three emails equal three channels. Use videos.insert resumable chunks, durable offset recovery, privacy, audience designation, disclosure and editable metadata. Confirm processing, privacy and canonical ID. No promise of Shorts classification. Verify project audit, consent UX, public upload eligibility and quotas before enabling. Obtain analytics and monetary scopes separately when needed.|
|Instagram Reels|Choose one documented professional-account login flow. For Facebook Login enumerate Pages and resolve the linked Instagram professional ID instead of using /me as the target. Stage a narrowly signed HTTPS object for provider fetch, create REELS container, poll until FINISHED, publish once and retrieve permalink. Handle expiration and processing errors.|
|Facebook Reels|Create a distinct Page adapter with granted Page tasks and token. Start a video_reels session, transfer, finish with intended visibility, poll and capture the Page post ID. Do not infer permission from Instagram linkage.|
|TikTok|Use creator info, preview, editable metadata, explicit visibility selection, interaction settings, disclosures and creator consent. No unattended Direct Post for a private team utility. Verify review and supported flow. Use approved inbox upload or export when necessary. Poll publish/status/fetch or verify callback before recording success.|
|Snapchat Spotlight|Verify authorized Public Profile access and posting eligibility. Create media, upload per provider specification, submit Spotlight, monitor processing/moderation. Retain create_snapchat_export_bundle for unavailable access. Export-ready never counts as posted.|

## 6 · Measurement, economics and learning

Schedule independent account syncs at 15 minutes, 1h, 6h, 24h, 72h and 7d after confirmation, then daily within policy and quota. Use webhooks where supported with signature and replay validation. Backfill missed pages with a cursor. Record timezone, provider definition, source, granularity, freshness and revision. Latest cumulative sample per post determines lifetime counters. Period changes require comparable endpoints. Handle downward revisions explicitly. Sum disjoint interval flows only. Never add follower snapshots or average percentages without denominators.

Show available views, likes, comments, saves, shares, followers/subscribers, net growth, watch minutes, average duration, retention curves, completion and revenue by account. Separate platform-native views and definitions. Provide consented YouTube Analytics reports including estimatedRevenue when eligible. Distinguish missing, delayed, zero, estimated, adjusted and settled. Reconcile settlement statements by period and currency, preserve amendments, support idempotent CSV imports with mapping preview. Do not add estimates to settlements or fabricate per-post allocations. Separate creator earnings from subscription receipts. No cross-account pooling, training, derived scoring or long-term retention of restricted data without applicable permissions. Maintain provider-specific refresh, deletion and revocation jobs.

For eligible first-party outcomes compare hook, layout, caption and length within account, niche, duration and post-age cohorts. Store exposure, policy/model version and selection reason. Begin in shadow mode. Use time-separated evaluation, uncertainty intervals and a predeclared minimum effect and power calculation. Use one variable per experiment. Promote only with adequate evidence, no quality regression and reversible rollout. Never automatically repost an underperforming clip.

Meter GPU/CPU seconds, model tokens, generated seconds, storage-days, egress, API usage, rendering retries and vendor fees per tenant and source. Reserve estimated cost before work and release unused reservations. Alert at 80% and suspend optional spend at 100%. Cache transcript and analysis by tenant, input hash and revision. Example planning inputs only: 3 channels × 2 posts/day × 30 = 180 deliveries. At 3 approved clips per source hour and one destination each, budget 60 source hours. At 8 Mb/s that is about 216 GB of originals before derivatives. Monthly cost = fixed services + 60 × measured analysis cost/hour + render count × measured cost/render + retention + egress + optional generation. Compare 1×, 5× and 20× with dated region quotes and actual benchmarks before pricing. Track cost per accepted clip including rejected candidates. Use Stripe Billing behind a provider interface subject to merchant eligibility, signed deduplicated webhooks, server-side entitlements, grace periods and export access.

## 7 · Interface, infrastructure and assurance

Design a compact responsive workspace with neutral graphite surfaces, high-contrast type, restrained teal actions, semantic status icons and light mode. Persistent workspace/account switcher, date/timezone, global stop and job drawer. Dashboard leads with next deliveries, blocked reasons, costs and data freshness. Discovery cards show provenance and rights. Library supports resumable uploads, search, versions and bulk actions. Studio places transcript left, vertical safe-area preview center, inspector right and multitrack timeline below. Support keyboard trims, undo, compare revisions, explicit save status and cost-aware render. On phones prioritize review, approve and stop.

Accounts show external ID, scopes, health, per-channel schedule and reconnect. Calendar has one lane per destination with overlapping progress, retry reason and remote link. Rules editor previews next seven days, collisions, costs and exclusions without posting. Analytics and revenue drill down to source records. Operations shows queue age, model health, dead letters and provider availability. Include member, billing, privacy, audit and deletion screens. Implement skeleton, empty, stale, permission-denied, offline and partial-error states. Meet WCAG 2.2 AA with keyboard and screen-reader checks. No fixture totals in production.

Use managed OIDC, MFA for privileged roles, secure HttpOnly sessions, CSRF defense and exact CORS origins. Roles owner, administrator, editor, publisher, analyst and billing with explicit grants. Only owner/admin can connect accounts and authorize rules. Editors cannot publish. Limit financial data separately. Use single-use state bound to user, workspace, provider and redirect with ten-minute TTL and PKCE where supported. Encrypt grants with KMS envelope keys, redact callback URLs, rotate and revoke. Restrict worker egress, block private network fetches, validate redirects and run media tools unprivileged with resource/time limits. Keep untrusted filenames out of shell commands. Define retention by data class, export and delete workflows, backup expiry, subprocessors and consent before commercial launch.

Provision via Terraform, separate staging and production accounts, CloudFront plus private S3 frontend, TLS ALB, private ECS and RDS, SQS dead-letter queues, Secrets Manager, CloudWatch and OpenTelemetry. Keep API and scheduling services online without a laptop. Scale render compute against oldest job and GPU demand. Use short-lived CI identities, pinned images, SBOM, dependency/license checks, migration dry runs and staged rollout. Expand schema before code changes, contract only after rollback window. Canary one authorized destination, then three, then tenants. Alert on failed refresh, oldest due age above 60s, unknown outcome, repeated QC failure, stalled sync and spend. Target 99.9% monthly API availability, p95 ordinary reads below 500 ms at 50 concurrent users, RPO 15 min and RTO 4h. Verify with restore drills. No provider uptime promises.

## 8 · Execution gates and release evidence

1. **Baseline.** Run clean Python environment, pytest -q, npm ci and npm run build under frontend, record OS, FFmpeg filters, available models and test durations. Preserve test_acceptance and test_story_and_editing coverage for recovery, chess, podcasts, tutorials, subtitle updates, long-form and Snapchat export. Snapshot outputs on rights-cleared fixtures. Separate strict real-model tests from offline fallback tests. Record actual failures before claiming root causes.
2. **Tenant foundation.** Import read-only SQLite snapshot and local files into staging using a restartable mapping manifest. Validate row counts, relationships, checksums, timezones, missing media and historical IDs. Keep ambiguous platform-only history unassigned. Require reconnection when destination identity cannot be verified. Default imported schedules to paused. Rehearse twice with identical outcomes. Freeze writes, take final delta and switch one writer. Roll back by suspending delivery, reconciling external receipts and restoring last consistent mapping. Never replay live actions blindly.
3. **Three-channel proof before creative expansion.** Inject three distinct due deliveries. Hold A behind a test barrier until B and C begin. Assert all three transfers overlap and begin within five seconds of each other with capacity and quota available across 100 trials. With A blocked for 90s, B and C must finish independently. Repeat with A revoked, 429, worker death, duplicate message, response loss, pause and expired rights. Require zero early sends, unintended duplicates or cross-account token use. Check DST and late slots. Then verify three separately authorized private uploads with redacted channel IDs, timestamps and provider receipts. Never publish publicly to pass a test.
4. **Editorial proof.** Build 60 licensed fixtures across six niches with multiple languages, noisy audio, silence, two speakers, rapid cuts and screen recordings. Two reviewers annotate boundaries and rank blind against baseline. Target ≥80% of eligible sources with a complete usable top-three moment, ≥70% preference for revised edits, ≥95% sampled frames preserving key subject, no placeholder captions or major context reversals, p95 caption onset error ≤250 ms on annotated speech. Report WER by language and failure cases. Measure 1-hour source to three 45s exports on named hardware, starting target ≤30 min warm. Revise presets before enabling unattended delivery.
5. **Integrations and reporting.** Contract-test all five providers, stale scopes, signed URLs, token refresh races, moderation and delayed IDs. Prove 100→125, repeated imports, corrected earnings and null handling. Require live evidence per enabled capability. Label every unsupported path honestly. No declaration of five-platform automation while a connector remains export-only.
6. **Commercial release.** Test isolation across two tenants and every role, account offboarding, billing replay, recovery and accessibility. Run a 72-hour staging soak with simulated provider failures and at least 1,000 synthetic deliveries. Require no lost intents, no duplicate confirmed side effects, bounded queues after recovery, no unresolved critical security issues and a tested kill switch. Provide the owner a capability matrix, cost sheet, incident procedures, deployment URL, rollback results and remaining provider approvals. Distinguish implemented, verified in staging, verified live and blocked.

## Reference register

Validate these primary references against actual app access before each release. Architecture choices, budgets and acceptance thresholds above are proposed engineering decisions.

- [YouTube upload](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) · [Developer policies](https://developers.google.com/youtube/terms/developer-policies-guide) · [Derived metrics and storage](https://developers.google.com/youtube/terms/derived-metrics-policy) · [Reports](https://developers.google.com/youtube/analytics/reference/reports/query)
- [Meta Instagram collection](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api) · [Facebook Reels publish](https://www.postman.com/meta/facebook/http-request/23987686-0b79260c-96bd-49de-875b-6076213785fc)
- [TikTok sharing requirements](https://developers.tiktok.com/docs/en/content-sharing-guidelines) · [Snap asset management](https://developers.snap.com/marketing-api/Public-Profile-API/ProfileAssetManagement)
- [FFmpeg license](https://ffmpeg.org/doxygen/trunk/md_LICENSE.html) · [Higgsfield API](https://docs.higgsfield.ai/docs) · [Adobe rendering](https://helpx.adobe.com/my_en/after-effects/desktop/render-and-export/automate-rendering/automated-rendering-network-rendering.html) · [AWS Batch GPU](https://docs.aws.amazon.com/batch/latest/userguide/batch-gpu-ami.html)

## Appendix A · Source inventory at 82aeea0

Lines refer to the reconstructed added lines. Counts include blank lines. Symbols are top-level Python functions/classes or frontend API calls. Use this as the change-impact checklist.

- `.env.example` · 58 lines
- `.gitignore` · 185 lines
- `README.md` · 33 lines
- `backend/__init__.py` · 2 lines 
- `backend/config.py` · 205 lines Settings, mask_secret, get_masked_env_status, update_env_values
- `backend/database.py` · 521 lines utc_now_iso, _get_or_create_fernet, encrypt_token, decrypt_token, get_connection, db_session, _apply_migrations, init_db, log_activity, get_app_setting, get_all_app_settings, set_app_setting
- `backend/main.py` · 1115 lines _youtube_import_job, lifespan, health_check, get_dashboard, toggle_pause, trigger_emergency_stop, serve_media, download_clip_export, list_videos, get_video_detail, upload_videos, init_chunked_upload, get_chunked_upload_status, upload_chunk, complete_chunked_upload, check_youtube_url, import_youtube_url, trigger_analyze, delete_video, list_jobs, cancel_job, retry_job, list_presets, generate_shorts, list_clips, update_clip, regenerate_clip, reject_clip, delete_clip, generate_longform, list_longform, download_longform_export, get_discovery, post_discovery_refresh, discovery_feedback, get_auth, post_authorize, post_pause_publishing, list_publish_queue, add_to_publish_queue, approve_and_publish, retry_publish, cancel_publish, list_social_accounts, start_oauth, oauth_callback, disconnect_account, get_analytics, post_analytics_metric, post_sync_analytics, get_settings_endpoint, update_settings_endpoint
- `backend/models.py` · 118 lines YouTubeImportRequest, ChunkedUploadInitRequest, AnalyzeRequest, GenerateShortsRequest, UpdateClipRequest, RegenerateClipRequest, GenerateLongformRequest, AuthorizePublishingRequest, QueuePublishRequest, RecordAnalyticsRequest, DiscoveryFeedbackRequest, DiscoveryRefreshRequest, SettingsUpdateRequest
- `backend/services/__init__.py` · 1 lines 
- `backend/services/analytics_engine.py` · 290 lines record_analytics_metric, sync_youtube_published_metrics, recompute_learning_insights, get_analytics_summary
- `backend/services/discovery_engine.py` · 194 lines _get_niche_preferences, refresh_recommendations, list_recommendations
- `backend/services/editing_engine.py` · 607 lines track_subject_x_and_faces, _compute_keep_segments, _pick_bgm_file, _get_whoosh_file, _build_shot_video_filter, run_quality_review, render_short_clip
- `backend/services/longform_engine.py` · 568 lines _jaccard_similarity, _select_narrative_sections, _render_slate_card, _fmt_chapter_ts, generate_longform_job, _run_longform_build
- `backend/services/publishing_manager.py` · 154 lines _parse_iso, get_publishing_auth_status, authorize_publishing_session, pause_publishing_session, emergency_stop_publishing, can_execute_publish
- `backend/services/shorts_engine.py` · 359 lines _pick_distinct_highlights, generate_shorts_cycle_job, regenerate_single_clip_job
- `backend/services/shot_planner.py` · 375 lines _sample_clip_semantics, _nearest_sample, _box_center_to_crop, build_shot_plan, validate_shot_plan, _summarize_shot_plan
- `backend/services/social_oauth.py` · 592 lines compute_content_hash, get_oauth_config_status, build_oauth_authorize_url, handle_oauth_callback, disconnect_social_account, _refresh_youtube_token_if_needed, create_snapchat_export_bundle, enqueue_publish_item, publish_item_job
- `backend/services/subtitle_engine.py` · 407 lines hex_to_ass_color, _format_ass_time, _format_srt_time, _choose_safe_margin_v, _extract_words_for_range, generate_subtitles
- `backend/services/thumbnail_metadata.py` · 260 lines _load_font, extract_best_frame, _try_ai_thumbnail_image, generate_thumbnail, generate_clip_metadata
- `backend/services/video_analysis.py` · 1198 lines _get_whisper_model, _compute_acoustic_signature, _diarize_segments_acoustically, _transcribe_chunked, _detect_scenes_and_visuals, _detect_content_domain, _build_unified_timeline, _get_learning_multipliers, _starts_with_dangling_context, _build_story_candidates, _score_story_candidate, analyze_video_pipeline
- `backend/services/worker_queue.py` · 245 lines WorkerQueue
- `backend/services/youtube_intel.py` · 345 lines extract_youtube_id, parse_timestamp_seconds, _base_ydl_opts, _score_comment_sentiment, check_youtube_source_and_intel, download_authorized_youtube_video, save_youtube_intel
- `backend/utils/__init__.py` · 1 lines 
- `backend/utils/ffmpeg_helper.py` · 305 lines get_ffmpeg_bins, escape_ffmpeg_filter_path, run_ffmpeg, probe_video, extract_audio_wav, detect_silences, synthesize_ambient_bed, synthesize_whoosh_sfx
- `backend/utils/llm_client.py` · 208 lines _extract_json_block, LLMClient
- `backend/utils/vision_helper.py` · 261 lines _iou, detect_faces_in_frame, _find_peak_indices, _longest_uniform_chain, _detect_chessboard_grid, _count_grid_peaks, detect_visual_objects, analyze_frame_semantics
- `frontend/index.html` · 12 lines 
- `frontend/package-lock.json` · 2686 lines
- `frontend/package.json` · 26 lines
- `frontend/postcss.config.js` · 6 lines 
- `frontend/src/App.tsx` · 144 lines dashboard, emergencyStop, getAnalytics, getDiscovery, getPresets, getSettings, listAccounts, listClips, listJobs, listLongform, listPublishQueue, listVideos, togglePause
- `frontend/src/api.ts` · 120 lines 
- `frontend/src/components/Layout.tsx` · 165 lines 
- `frontend/src/index.css` · 20 lines 
- `frontend/src/main.tsx` · 10 lines 
- `frontend/src/pages/AccountsPage.tsx` · 106 lines disconnectAccount, startOAuth
- `frontend/src/pages/AnalyticsPage.tsx` · 284 lines recordMetric, syncAnalytics
- `frontend/src/pages/AnalyzerPage.tsx` · 391 lines analyzeVideo, generateShorts, getVideoDetail
- `frontend/src/pages/DashboardPage.tsx` · 255 lines authorizePublishing, pausePublishing
- `frontend/src/pages/DiscoveryPage.tsx` · 131 lines discoveryFeedback, importYoutube, refreshDiscovery
- `frontend/src/pages/LongformStudioPage.tsx` · 244 lines generateLongform, queuePublish
- `frontend/src/pages/PublishingQueuePage.tsx` · 151 lines approvePublish, authorizePublishing, cancelPublish, retryPublish
- `frontend/src/pages/SettingsPage.tsx` · 290 lines updateSettings
- `frontend/src/pages/ShortsStudioPage.tsx` · 543 lines queuePublish, rejectClip, updateClip
- `frontend/src/pages/UploadPage.tsx` · 383 lines analyzeVideo, cancelJob, checkYoutube, completeChunkedUpload, deleteVideo, getChunkedStatus, importYoutube, initChunkedUpload, retryJob, uploadChunk, uploadVideos
- `frontend/src/types.ts` · 233 lines 
- `frontend/tailwind.config.js` · 15 lines 
- `frontend/tsconfig.json` · 19 lines 
- `frontend/tsconfig.node.json` · 14 lines 
- `frontend/tsconfig.tsbuildinfo` · 2 lines ts
- `frontend/vite.config.ts` · 16 lines 
- `init_db.py` · 15 lines main
- `requirements.txt` · 18 lines 
- `run.py` · 120 lines check_runtime, main
- `start.bat` · 89 lines 
- `stop.bat` · 10 lines 
- `tests/test_acceptance.py` · 296 lines _create_spoken_test_video, _create_60min_test_video, _wait_for_job, test_full_acceptance_workflow
- `tests/test_story_and_editing.py` · 233 lines _draw_chess_frame, _draw_podcast_frame, _draw_tutorial_frame, _make_video_from_frame, test_chess_podcast_tutorial_and_policies

## Appendix B · Legacy API migration checklist

For each route create a contract test, assign a v1 replacement or documented removal and migrate callers before retirement. Line numbers in backend/main.py.

|Method|Path|Handler|Line|
|---|---|---|---|
|GET|`/api/health`|health_check|160|
|GET|`/api/dashboard`|get_dashboard|178|
|POST|`/api/system/pause`|toggle_pause|223|
|POST|`/api/system/emergency-stop`|trigger_emergency_stop|230|
|GET|`/api/media/{folder}/{filename}`|serve_media|239|
|GET|`/api/clips/{clip_id}/export`|download_clip_export|253|
|GET|`/api/videos`|list_videos|268|
|GET|`/api/videos/{video_id}`|get_video_detail|282|
|POST|`/api/videos/upload`|upload_videos|333|
|POST|`/api/videos/upload/chunked/init`|init_chunked_upload|401|
|GET|`/api/videos/upload/chunked/{upload_id}/status`|get_chunked_upload_status|422|
|POST|`/api/videos/upload/chunked/{upload_id}/chunk`|upload_chunk|433|
|POST|`/api/videos/upload/chunked/{upload_id}/complete`|complete_chunked_upload|465|
|POST|`/api/videos/youtube/check`|check_youtube_url|516|
|POST|`/api/videos/youtube/import`|import_youtube_url|525|
|POST|`/api/videos/{video_id}/analyze`|trigger_analyze|574|
|DELETE|`/api/videos/{video_id}`|delete_video|586|
|GET|`/api/jobs`|list_jobs|620|
|POST|`/api/jobs/{job_id}/cancel`|cancel_job|626|
|POST|`/api/jobs/{job_id}/retry`|retry_job|634|
|GET|`/api/presets`|list_presets|645|
|POST|`/api/videos/{video_id}/shorts/generate`|generate_shorts|650|
|GET|`/api/clips`|list_clips|664|
|PATCH|`/api/clips/{clip_id}`|update_clip|696|
|POST|`/api/clips/{clip_id}/regenerate`|regenerate_clip|755|
|POST|`/api/clips/{clip_id}/reject`|reject_clip|765|
|DELETE|`/api/clips/{clip_id}`|delete_clip|774|
|POST|`/api/videos/{video_id}/longform/generate`|generate_longform|790|
|GET|`/api/longform`|list_longform|828|
|GET|`/api/longform/{project_id}/export`|download_longform_export|850|
|GET|`/api/discovery`|get_discovery|865|
|POST|`/api/discovery/refresh`|post_discovery_refresh|873|
|POST|`/api/discovery/{item_id}/feedback`|discovery_feedback|878|
|GET|`/api/publishing/authorization`|get_auth|890|
|POST|`/api/publishing/authorize`|post_authorize|895|
|POST|`/api/publishing/pause`|post_pause_publishing|902|
|GET|`/api/publishing/queue`|list_publish_queue|907|
|POST|`/api/publishing/queue`|add_to_publish_queue|919|
|POST|`/api/publishing/queue/{pub_id}/approve`|approve_and_publish|975|
|POST|`/api/publishing/queue/{pub_id}/retry`|retry_publish|986|
|POST|`/api/publishing/queue/{pub_id}/cancel`|cancel_publish|998|
|GET|`/api/accounts`|list_social_accounts|1012|
|GET|`/api/accounts/oauth/{platform}/start`|start_oauth|1022|
|GET|`/api/accounts/oauth/{platform}/callback`|oauth_callback|1031|
|POST|`/api/accounts/{platform}/disconnect`|disconnect_account|1046|
|GET|`/api/analytics`|get_analytics|1055|
|POST|`/api/analytics/record`|post_analytics_metric|1060|
|POST|`/api/analytics/sync`|post_sync_analytics|1065|
|GET|`/api/settings`|get_settings_endpoint|1073|
|PUT|`/api/settings`|update_settings_endpoint|1092|
|GET|`/{full_path:path}`|serve_spa|1108|

## Permanent frontend supplement

The [creative frontend specification](docs/FRONTEND_MASTER_SPEC.md) applies to public and authenticated experiences alongside the execution gates. Preserve provider safety and verify every enabled interaction against its actual data source.
