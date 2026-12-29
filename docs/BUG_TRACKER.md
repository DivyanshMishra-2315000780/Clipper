# Defects and evidence

|Priority|Finding|State|
|---|---|---|
|P0|Tests pointed media and configuration at developer storage|Isolated before collection, verified locally|
|P0|Media endpoint accepted root and internal directories. Settings accepted storage and key overrides. Credential masks included secret fragments|Restricted locally, still requires authentication for hosting|
|P0|Incomplete chunk sets, invalid streams and upload-based rights claims|Local validation added. Evidence workflow outstanding|
|P0|Placeholder speech could become an edit|Missing weights now fail. Cached fallback excluded from analysis and render paths|
|P0|Second YouTube row rejected by SQLite unique platform|Reproduced. Replace in tenant store without changing live SQLite|
|P0|Schedules sent immediately, cancelled drafts revivable, provider IDs mistaken for publication|Unsafe external path held, local approval transitions guarded. Dispatcher and verification outstanding|
|P0|Snapshots 100 then 125 produce 225|Reproduced on original code|
|P1|Daemon workers, global authorization, platform OAuth state and incomplete revocation|Local only. Requires independent durable processing|
|P1|Broad dependency ranges, unverified external releases and tracked generated artifacts|Open|

PostgreSQL accepts three distinct channel IDs per workspace and rejects duplicates. SQLite still has one platform slot. The new account catalog has no connected grants. Do not switch the legacy UI to it yet.

Resolved locally: 100 then 125 now returns one post, 125 views and a +25 change. Repeat API imports preserve totals. No truncation at 25 posts. Unknown provider shares, saves and likes are distinct from zero. Historical manual zeros cannot be disambiguated.

Local prevention: a sandbox launch now ignores existing storage, database and provider environment settings. Role and expiry checks cover the separate v1 reader only. Browser smoke originally loaded Vite with the wrong Tailwind working directory. Corrected it and added computed style verification.

Resolved login gap locally. Callback replay, expired handoffs, wrong membership and stale account rows after role downgrade covered by tests. External issuer verification and production retention remain open.

Resolved locally the catalog gap for short and long-form project relationships. Missing references are explicit. A changed project definition rolls back new database inserts. Existing corrupt bytes stop verification without replacement. Unreferenced objects after failure require operator reconciliation.

Fixed the risk of silently appending a new mapping after a successful two-pass rehearsal. Subsequent runs in a sealed workspace must match the stored mappings. The change preview separately captures file-only changes even if the SQLite hash is unchanged. Direct operator writes outside the importer remain outside this guarantee.

The application-only insert restriction recorded above could be bypassed by another operator client. Migration 0006 now blocks direct legacy inserts after a receipt exists and serializes competing writers in the same workspace. The guard depends on the documented restricted role grants.

The new account insert guard exposed test setup that inserted native accounts without setting workspace scope. The first rerun stopped at test_authenticated_accounts_api with SQLSTATE 42501. Updated both account fixtures to select their workspace explicitly. Preserved the guard. Verified stale epochs and unresolved remote outcomes keep the writer blocked.

Tenant delivery checks prevent early dispatch, overwrite on reconnect, stale lease updates and automatic re-upload of uncertain transfers. Legacy clients still select by platform. Keep them disconnected from tenant publishing.

Fixed stale rule and grant approval after rescheduling, missed cost estimates during scheduling, and a reconnect gap during handoff. Corrected generated header casing and quiet-hour tuple handling after the first TypeScript build failed. Updated the stale read-only label.

## Creative integration

Fixed a dashboard JSX parse error, same-document Shorts navigation, stale analyzer replies, clipped comparison captions, the authorization selector label and low contrast. The WebGL program initially failed to link due to mismatched uniform precision, then produced a black texture from mismatched RGB and RGBA formats. Both faults are corrected. The test checks GL errors, forced loss and recovery. The browser fixture now loads a fresh document before injecting a sample cut and uses the analyzer's current media path after leaving the library.

## V2 local composition foundation

Existing reliability tests exposed stale OAuth state, local host and origin handling, and approval without an active session. Updated local main.py and social_oauth.py. The first change intercepted CORS preflight with 403. Restored the CORS handler for OPTIONS and verified the expected 400 response. Kept separate in-progress queue changes untouched.

## 2026-12-29 · Visual redesign V2 and integrated source timeline

Fixed the sticky sequence losing its visible stage, empty mobile preview during decode, inspector hiding captions, crowded transport, indistinct waveform and the Vite alternate-port POST rejection. The three-short timeout reproduced twice before the finishing graph change and passed afterward. Heavy concurrent rendering still affects motion. Preview text layout, timing on variable-rate sources and touch editing with the software keyboard need further checks. A review of the actual recorded edit showed undo left the inspector on the following cue. The inspector now follows the active cue, text focus pauses the preview, and a Hindi split/undo/reload regression verifies the correction.

## 2026-12-29 · V2 review verification for 7a3297e

Verified the caption inspector now edits the displayed cue after split and undo. The second cue was checked by index and the following cue stayed unchanged. Both editor recordings were replaced. Verified a cross-account drop sends no command and an allowed same-account move returns the delivery to approval. Keyboard and physical touch drag coverage remain open.

## 2026-12-29 · V3 local production and evaluation checkpoint

Fixed stale estimated caption intervals, missing-probability fallback, color-matrix mismatch and a narrow-screen toolbar collision. Tests initially placed a probe outside the intended insert, attempted to organize an unseeded collection and expected one phrase across a 500 ms pause. Corrected the fixtures and verified both grouped and split timing cases. Portrait processing still needs profiling. No approved corpus is available.

## 2026-12-29 · V3 media and verification follow-up

Resolved excessive full-frame blending on portrait fills and an off-by-one manual frame step. Added explicit multiline bounds and rechecked font output. Long waveform peaks now spool to disk in variable-sized tiles. Replayed an interrupted screen capture after an anomalous clock jump and verified the replacement duration.

## 2026-12-29 · V3 review, revision comparison and offline intake

A stricter admission schema exposed a removed json import used by FFprobe. Restored it and reran both intake tests. Original source drift with identical length and modification time is now detected at review. A browser test reused the prior player instead of reloading the same hash route. The revised test reloads explicitly. The comparison modal inherited drawer dimensions and overflowed. Scoped the dialog sizing and repeated the desktop and narrow tests successfully.
