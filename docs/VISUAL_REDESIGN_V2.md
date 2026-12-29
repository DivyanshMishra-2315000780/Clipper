# Clipper visual redesign V2

Reference build 634610c scored 67/100 in the supplied external review. Its 79 PNGs, 32 interaction clips and two tours are preserved outside Git. The running loopback site served the same JS and CSS hashes at intake. Existing queue and database reliability edits are independent of this change.

|Area|Issue at intake|Acceptance check|
|---|---|---|
|Opening and workflow|Disconnected motion and repeated landscape footage|Scroll through the edit without wheel capture, inspect reduced motion and dedicated original studies|
|Home|Static summary, generic cards and little sense of current work|Inspect media, pending work, failures, configurable sections and honest empty reporting|
|Library|Large permanent upload forms and blank grid|Browse posters, selection, filtering, upload, versions and batch actions|
|Discovery|Text-dense cards with unclear provenance|Compare leads, see source origin, license and evidence before ingest|
|Studio|Configuration dominates a small player and timeline|Resize panels, manipulate composition and tracks, reload saved decisions, inspect exported frames|
|Captions|No visual preview or direct manipulation|Edit and place multilingual cues, inspect the actual render|
|Distribution|Range filters without a calendar, dense rules|Compare independent account lanes, inspect periods, permissions and approval flow|
|Analytics|Simple bar display|Inspect observed metrics, gaps, definitions, dates and accessible tables|
|Mobile and continuity|Crowded sideways navigation, uneven spacing and motion|Test touch navigation, keyboard, dark and light appearances and all prior viewport widths|

Recording and measurement results follow verification. Gate 4 editorial acceptance remains a separate requirement.

## 2026-12-29 · Visual redesign V2 and integrated source timeline

The source workspace is implemented under frontend/src/editor. The Home, MediaDesk and Observations components, page integrations and responsive Layout use real local data. The tenant Calendar uses the existing operations feed and command API. The two applications keep separate sessions, permissions and assets. No public deployment or external transfer was attempted.

|Area|Verified locally|Still open|
|---|---|---|
|Opening|Scroll phases, exposure of waveform and selected moments, portrait cards, caption variants, route labels, WebGL and recovery, reduced motion, eight original studies|The waveform and destinations are illustrative. No real customer interviews or per-film ambient color sampling|
|Home|Playback, configurable order, command search and theme change. Activity tested with an explicitly simulated job|Real revenue and cost feeds, larger job volumes and hosted personalization|
|Media|Eight uploaded originals, posters, on-demand hover, list, grid, multiple selection, drawer, detail and analysis entry|Nested shared folders, large-library virtualization and cache eviction|
|Discovery|Saved filtering, linked posters, detail and search. Comparison, save and authorized import remain available|Remote thumbnails and trustworthy per-channel or trend feeds|
|Studio|Two-video composition, title, timed captions, waveform, trim and ripple operations, crop, transform, safe area, two-point position changes, primary volume, comparison, undo, revision storage and FFmpeg export|Arbitrary track stacking, audio mixing, full transition and brand libraries, hosted project history, perceptual preview parity|
|Captions|Preset and custom style controls, transcript navigation, inline correction, split/undo, Hindi save and pixel checks|Precise per-word alignment, font and language review|
|Distribution|Day, week, month, per-channel lanes, three private test assignments, approval and account pause/resume|Authenticated poster endpoint, real transfer validation, drag and drop across timezone boundaries|
|Analytics|Focus and selection, curve, metric selector, table and missing-data states|Per-second retention, publishing heatmaps and metered costs|
|Mobile|Bottom navigation, More, preview above inspector and narrow time grids|Physical phones and virtual keyboards|

Three passes and timing samples are recorded in [visual QA](VISUAL_QA_REPORT.md) and [performance](FRONTEND_PERFORMANCE.md). No new independent score has been assigned. Local demonstrations do not clear the Gate 4 editorial evaluation.
