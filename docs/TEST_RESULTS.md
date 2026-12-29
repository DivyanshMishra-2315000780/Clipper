# Local verification · 28 December 2026

- Windows 11 Pro, i9-13900H, 20 logical CPUs, 31.75 GiB visible RAM, Iris Xe, no CUDA detected. Git 2.51.0, Node 24.10.0, npm 11.6.1. Default Python 3.14.11. Used Python 3.13.9 from the existing environment to create a fresh venv under .tmp/gate1. Clean install and pip check passed. Docker and PostgreSQL absent from PATH.
- Original sources in a Git archive without .env or library data. Two original tests passed in 142.00s, using imageio FFmpeg and fallback probing. Original SQLite reproduced UNIQUE constraint failed on social_accounts.platform and views 225 on two snapshots of one post.
- Clean environment with imageio FFmpeg 9.0.2 and isolated FFprobe 2023-02-13. Verified ass, subtitles, loudnorm, concat, scale, crop, overlay, silencedetect. Local tiny model SHA-256 dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1. No network weight fetch. Strict real-model acceptance and story tests passed in 153.75s during development. Four focused local boundary tests passed in 6.79s.
- Synthetic 3600-second upload has two transcription chunks. Synthesized Windows speech yields real word timings, three distinct short exports, captions, thumbnails, long-form and a local Snapchat bundle. Synthetic chess, tutorial and podcast shot checks, interrupted job recovery and edited SRT passed. These are functional checks, not a quality benchmark.
- In .tmp/gate1/frontend, npm ci installed 181 packages. TypeScript forced build and production build passed, 1593 modules. Chrome headless against isolated loopback Uvicorn served the rebuilt frontend, visited ten tabs, checked upload and queue notices and both media tools in health. No browser page exceptions or HTTP errors.
- Initial prerelease range for the isolated Windows PostgreSQL package failed with npm ETARGET. Explicit 17.12.0-beta.19 installed successfully. PostgreSQL executable reports 17.12.
- Run from repository root with `python -m pytest -q --durations=5` in the isolated environment. Use Windows System.Speech and set CLIPPER_TEST_MODEL if the local tiny weights are elsewhere. Run `python -m pytest -q tests/test_local_boundaries.py` for the model failure and local controls alone.
- Gate 1 checkpoint after all local changes, including draft guard, replay and rights assertions. Six tests passed in 137.69s. Real workflow 116.74s, story and editing 16.56s. Rebuilt UI in 3.63s and reran browser smoke successfully.

## PostgreSQL rehearsal

Install requirements-tenant.txt in a clean Python 3.13 environment. Set CLIPPER_TEST_PG_BIN to a local directory containing initdb, postgres and pg_ctl. Run `python -m pytest -q tests/tenant`. The fixture creates a new SCRAM-protected loopback cluster on an ephemeral port and shuts it down. It accepts no database URL. No cluster binaries means explicit skips.

Two tests passed in 8.71s. Reapplied Alembic head, exercised restricted role with no scope and two scopes on the same connection, three account IDs, duplicate and cross-workspace rejection. Verified identical snapshot replay, stable UUIDs, UTC normalization, retained leading zeros, missing media, skipped empty slots, unassigned history, changed checksum rejection and retry. No source changes. Local only.

## Analytics verification

Three API and isolated HTTP adapter tests passed in 3.82s. Checked tied timestamps, corrections, invalid IDs, incomplete counters, per-platform separation, 50+10 batches twice, partial 429 and a wrong-channel response. Browser entered two samples for the same ID and observed 125 views and +25. Production build passed in 3.20s. Combined run before session changes passed 11 tests in 156.70s.

## Session and sandbox verification

Combined clean run with PostgreSQL enabled passed 12 tests in 161.45s. Media workflow 124.17s and story/interactive editing 20.22s. Checks include unknown principal, missing cookie, MFA, expiry, revocation, all six roles, absent membership, pagination and hidden sensitive fields. After adding the sandbox launcher test and optional dependency collection guard, reran all 11 non-media tests with PostgreSQL enabled in 17.65s. The two media tests were unchanged. The base venv separately collected ten local tests and skipped the optional tenant module as intended. No single 13-test run claimed.

Browser verification used installed Chrome and Playwright Core 1.66.1. Both the isolated production bundle and development server passed navigation and cumulative counter checks. The checked-in script starts a new local API and Vite, verifies ten tabs, CSS, upload and publishing messages and a manual 100 -> 125 (+25) workflow. First script run warned of missing Tailwind sources. Fixed the working directory and reran with computed style assertion, no warning. Run `npm.cmd --prefix tests/browser ci` then `npm.cmd --prefix tests/browser test` with frontend dependencies installed and CLIPPER_TEST_PYTHON set to the absolute venv interpreter path. Browser checks do not contact providers.

## Managed sign-in and tenant frontend

Reverified f66bcf2 with 11 passed in 16.31s and ten-tab Chrome smoke. After implementation 21 targeted tests passed in 21.64s including the tenant HTTPS browser test. Both clean builds and legacy smoke passed. See [local verification](verification/gate-2-login.md).

## Frozen editor archive

Full local suite with Chrome and temporary PostgreSQL passed 24 tests in 177.16s. Editor acceptance 132.62s including the new two-pass verification, story and editing 19.41s, browser 3.29s. After adding the separate restore check reran the four foundation tests in 13.78s, all passed. See [archive evidence](verification/gate-2-library.md).

## Rehearsal report and offline comparison

Full 24-test run with the receipt passed in 177.23s. Added delta coverage and a separate reader role, then reran all 15 tenant tests in 18.00s. Both clean production builds passed. See [measurements and coverage](verification/gate-2-review.md).

## Database import guard

26 passed in 173.26s with the direct-insert guard. After adding reconstruction to a second database, 17 tenant tests passed in 23.37s. See [drill evidence](verification/gate-2-recovery.md).

## Offline handoff

Full suite 30 passed in 195.61s. After the final source inventory addition all 28 non-media tests passed again in 33.34s. Used c80cc21 plus the respective handoff changes in private test copies to exclude concurrent edits to the local server. The final media paths were unchanged by inventory. The first fixture failure, database recovery checks and limitations are recorded in [handoff evidence](verification/gate-2-handoff.md).

## Gate 3 local distribution

Reproduced aa0bf57 on a clean source export, 30 passed in 355.38s including real model editing 270.78s, story checks 38.29s and Chrome 5.91s. Installed missing psutil for measurement. First independent benchmark passed in 135.19s. 40 other tenant tests passed in 48.54s including OAuth, quota, crash, browser and FFmpeg. See [benchmark](CONCURRENCY_TEST_REPORT.md).

Isolated source export from c390904 plus the listed operator changes passed 52 tests in 235.06s across tests/tenant, test_analytics and test_local_boundaries. Both clean production frontend builds passed. Chrome exercised login, rule updates, private queue entry, stops, mobile theme, cancellation, workspace isolation, expiry, demotion and logout. The sample of 15 operations requests took 9.40 to 34.20 ms. Chrome test duration 4.48s.

Fresh npm installs passed both production builds. The ten-page studio smoke and new desktop and mobile visual script passed on Chrome, including a real synthetic video upload, grid playback, analyzer playback, resource read, WebGL recovery, keyboard search and synthetic cue edits. The targeted operator, distribution and boundary run passed 38 tests in 29.47 seconds excluding the two long drills. See [measurements](FRONTEND_PERFORMANCE.md).

Full isolated regression from the integrated backend and a pre-batch tenant build passed 55 tests in 361.76s. This includes the real editing pipeline (118.86s), story/policy tests (15.92s), a fresh [100-trial repeat](verification/gate-3-regression.json), actual process termination and lease expiry. The browser was rerun after the final batch UI and fixture changes, 1 passed in 19.96s. Ctrl+K filtering, day/week/month ranges, empty metrics, duplicate selection rejection and three separate private records passed. Final production builds passed in both the worktree and isolated site directory. No concurrent legacy edits were included in these runs.

## V2 local composition foundation

The initial local reliability, story, analytics and boundary run had 18 passes and three failures. The next targeted run had 21 passes and a preflight mismatch. After fixing preflight, 19 local boundary, composition and reliability checks passed in 26.57 s. Render checks measured two cut ranges, audio presence, duration, insert color and Hindi caption pixels. Pixel presence alone cannot certify shaping.

## 2026-12-29 · Visual redesign V2 and integrated source timeline

Production builds passed for the local and tenant entries. The smoke test initially stalled on analytics through an alternate Vite port. With the proxy host preserved, the ten local pages and real metric update passed. Production browser checks passed including WebGL recovery, both themes, width sweeps, local import, frame navigation, hover decode, generated shorts, a persisted split, Hindi caption split/undo and reload. The tenant browser and three composition tests passed together in 49.82 s, including cropped portrait output with no audio stream.

Initial broad run had 64 passes, three opt-in skips and one timeout. An isolated retry also exceeded 240 s generating the third short. Removing the extra silence-cut encode brought the three-short job to 213.96 s and the complete acceptance test passed in 518.14 s including long-form, local export and rehearsal. Two external browser collector problems were corrected during capture, a non-box discovery wrapper and a stale caption selection after undo. A PowerShell log redirection stopped a benchmark run at the tenant browser's stderr timing message. The disposable cluster was stopped and the run restarted with direct output.

## 2026-12-29 · V2 review verification for 7a3297e

The complete isolated regression set passed in two invocations. The full acceptance workflow passed separately in 518.14 s. The remaining 68 tests passed in 286.34 s with PostgreSQL, Chrome and both opt-in benchmarks enabled. Those 68 include the existing in-progress local reliability tests. A decoder warning about a missing moov atom appeared after the run with no failed assertion. Both final walkthroughs decoded with FFmpeg error checking. The expanded tenant drag test passed again in 17.35 s.

With test transports, 100 three-destination trials took 26.67 s. Maximum start skew was 73.16 ms. In the separate 90 s stall test the other two destinations took approximately 28 ms each, all three confirmed and none retried. The process-exit test reconciled after 90.56 s. These are isolated worker observations with no provider acceptance claim.

## 2026-12-29 · V3 local production and evaluation checkpoint

Local baseline 36 passed with 2 long cases deselected. Extended run 70 passed in 328.53 s. Full acceptance including 60-minute source analysis passed in 293.83 s and again in 168.16 s. Expanded targeted editor, benchmark and catalog tests 21 passed in 12.79 s after correcting three pause assumptions. These runs overlap. Both production builds, ten-route smoke and visual regression passed. Chrome recovered its WebGL context. First-frame observations were 1384 ms landing and 772 ms dashboard in one run. Six native frame pairs passed. See PREVIEW_EXPORT_PARITY.md and V3_PERFORMANCE_RESULTS.md.

100 simulated three-target trials in 27.34 s, maximum skew 42.97 ms, minimum observed overlap 17.46 ms and zero retries. During a 90 s A stall, B and C finished in 29.92 and 29.49 ms. Concurrent render test skew 4.75 ms. Lease recovery test reconciled after 90.42 s. No live provider calls. Disposable tenant review browser passed in 113.70 s.

## 2026-12-29 · V3 media and verification follow-up

Second extended run 76 passed in 253.41 s, with the local reliability module and full acceptance run separately. The 100-trial repeat had maximum skew 13.07 ms. While A stalled, B and C finished in 11.20 and 10.42 ms. Process exit reconciliation took 90.56 s. FFmpeg printed a malformed media warning during the negative fixture tests. The suite exited successfully.

Final targeted run 36 passed in 12.78 s including 11 local reliability tests. These overlap earlier runs. All ten transition types survived save, reload, export and pixel checks. A 301 s waveform, explicit multiline spacing, actual mixed sound and adaptive admission were exercised. Same six browser comparison frames and MP4 digest after optimization. Both production builds passed. Private range access, poster integrity and revocation passed. Desktop and mobile calendar proof with three decoded private thumbnails passed in 94.57 s. Blind comparison loaded two films at 1440 and 390 pixels without entering ratings.

## 2026-12-29 · V3 review, revision comparison and offline intake

The post-render evidence regression set passed 36 tests in 31.98 s. After strict schema validation, both independent intake paths passed in 23.35 s on disposable PostgreSQL. The assembly case covered missing evidence, changed edit, negative and excessive sync differences, missing source mappings, source mutation, stale manifest, idempotence and no delivery rows. Both frontend production builds passed. Browser comparisons at 1440, 390 and 320 px exercised two actual revisions, audio, seeking, end and replay. All six frame pairs remained within tolerance. MP4 SHA-256 d88a04eb6b83a96f052a789b49cbd678b4208f84b6c4a98b3dc403d5764835b0 was unchanged. Authenticated calendar and access-change test passed in 31.24 s. Keyboard cancellation and cross-account drops generated zero commands. The confirmed drop changed exactly one job to awaiting approval.

G:\Clipper-Visual-Review-V3.zip passed ZIP and extracted content checks on 164 files. All 162 linked assets resolved. Both H.264 walkthroughs decoded and were seekable. Captures use original studies and isolated data. The copied engineering samples have independent checksums. No real-world editorial scores or live publication receipts.
