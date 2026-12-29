# Clipper V3 implementation ledger

Intake at f92156b on development/clipper-saas. Independent review moved from 67 to 79/100. No V3 score. Retain the unrelated local queue, database, models, publishing manager and reliability test. Use disposable databases only.

|Order|Deliverable|Proof required|
|---|---|---|
|1|Characterize the existing timeline while encoding, cap parallel work and model threads, expose four policies|Five paired runs per policy, CPU and frame data, repeat three-account proof|
|2|Versioned multitrack project and migration from the source timeline|Save, conflict, reopen, restore and render actual layered video and audio|
|3|Shared preview and export, word decisions and interpolation|Matched timestamps, checked pixels and audio measurements, no invented speech evidence|
|4|Evidence plans and isolated benchmark with blind judging|No access outside authorized input, empty-corpus path, generated engineering fixtures only for smoke|
|5|Public interaction, operational pages, data persistence, mobile review|Responsive and keyboard checks with isolated data|
|6|Production builds, full regression, private V3 evidence|Measured limitations, archive verification and checkpoints|

7808c92 introduced local source revisions and worker export. 7a3297e added the interface and f92156b verified same-account rescheduling. The existing composition validator caps 24 primary intervals, 120 seconds, 300 cues, one title and one muted insert. The waveform loads a full channel under 32 MB and 180 seconds. Caption emphasis is estimated and the browser uses different text and grading than FFmpeg. Generated shorts and collections have separate state. The public WebGL path is optional.

Gate 3 production verification needs authorized private provider receipts, managed keys and staging. Gate 4 needs 60 licensed fixtures across six niches, two independent reviewers and the quantitative checks in the master. Neither can be certified by original animations. The dedicated benchmark folder contained no media at intake.

## Local milestone

- backend/resources.py, FFmpeg helper, video analysis and subtitle services set thread budgets and retain observed time spans. tests/perf_load.py and tests/browser/load.mjs exercise contention.
- backend/services/sequence.py, cutting_room.py, compositor.py, mix.py and director.py implement source decisions, frame and audio rendering, revision management and evidence plans. frontend/src/editor/Assembly.tsx is the opt-in editor. tests/test_sequence.py, tests/browser/parity.mjs and tests/compare_frames.py cover serialization, conflicts, audio and frames.
- frontend/src/showcase, components and pages include a scroll-linked cut rail, sampled ambient color, script controls, saved dashboard layout, media labeling, search, section views and mobile review controls. Some views require additional authorized data.
- backend/tenant/migrations/versions/0009_collections.py, delivery operator permissions, routes and frontend/src/tenant/Folders.tsx add scoped folders and bulk membership for registered delivery assets. Existing migrations were left intact. Tested only on disposable PostgreSQL.
- tools/quality.py, tools/judge.html and tests/test_quality.py add corpus intake, original technical rehearsal, local judging and contract tests. See REAL_VIDEO_BENCHMARK.md. No field evaluation is claimed.

Use Python 3.11+, FFmpeg with libass, FFprobe, Node and local model weights. Build via `npm.cmd --prefix frontend run build` and `npm.cmd --prefix frontend run build:tenant`. Run `python -m backend.sandbox` for a fresh loopback library at http://127.0.0.1:8000/studio. Switch to Shorts Studio after importing an original. Authenticated workspaces run separately.

The independent V2 score is historical. V3 has no external score. See V3_KNOWN_LIMITATIONS.md for outstanding work.

## Preview and performance follow-up

Updated compositor, sequence model, admission and mixing logic, assembly inspector, authenticated delivery routes and tenant calendar. The later implementation adds manual line gaps, adjacent-frame matching, load-sensitive admission, 301-second waveform coverage and protected preview access. See ADR 0007 for archive setup and rollback. Benchmark report aggregates independent annotations and retains nulls for missing evidence.

Hardware profiles and engineering rehearsals do not replace the three authorized live uploads or the editorial panel. No provider, staging or deployment verification claimed.
