# Isolated editorial benchmark

Run from the repository root in the Clipper Python environment. The scanner accepts direct media files in G:\Clipper-Benchmark-Input only with sibling JSON manifests. Supported categories are English podcast, Hindi podcast, Hinglish conversation, Two-speaker interview, Educational lecture, Gaming footage, Technology tutorial, Business interview, Screen recording and Long-form discussion. MP4, MOV, MKV or WebM. Use one JSON file per approved source.

```json
{
  "file": "example.mp4",
  "category": "English podcast",
  "language": "en",
  "authorized_local_edit_and_review": true,
  "rights_evidence": "Local reference to the owner's signed permission",
  "sha256": "Replace with the lowercase 64-character file digest",
  "reference": "Optional verbatim transcript for WER"
}
```

1. Run `python -m tools.quality scan`. Absent approval, mismatched hashes, duplicates, indirect files and external paths fail closed. A declaration requires actual owner verification. Keep the original rights evidence with the source.
2. Run `python -m tools.quality run`. The tool uses fresh offline storage and local weights. The existing analyzer receives the verified upload. Outputs go to random subdirectories of G:\Clipper-Benchmark-Output. Each includes local analysis, transcript, highlights, editorial plans and aligned SRT. The first supported moment is rendered as a control, a dialogue edit and three variations using word accents, phrase styling and portrait framing. Monitor completion with result.json. Incomplete runs or zero supported moments are excluded from review. Failure metadata records an exception class without paths. Raw files remain private.
3. Run `python -m tools.quality judge` and visit http://127.0.0.1:8765 on the same machine. Each independent reviewer uses an assigned anonymous code. A/B order is randomized per pair. Ten 1–5 ratings per cut and an overall selection are required. The SQLite file records the hidden cut order, alternating A/B ratings for each criterion, reviewer code, source hash, variant and preference. A repeated submission cannot count twice. Codes are local identifiers and do not authenticate independent reviewers. Keep the output directory and mapping away from reviewers. No results are submitted remotely.

The scanner found **0 approved inputs**. No review scores, real footage or benchmark review archive were created. Gate 4 needs the authorized 60-fixture corpus across the required niches, at least two independent reviewers, timing truth and the master acceptance checks. The tools do not self-certify.

## Engineering rehearsal only

A separate fixture outside the benchmark directories combined original motion with Windows-generated English speech. One supported 40.24 s moment produced five H.264 files in 236.45 seconds including source analysis. Sampled peak process-tree RSS 693,092,352 bytes and 93 total threads. All streams passed the 80 ms bound. This is a processing check, with no human ratings.

|Output|Render seconds|LUFS|dBTP|Duration delta ms|
|---|---:|---:|---:|---:|
|Control|13.45|−20.0|−3.4|10.00|
|Dialogue|24.49|−14.3|−1.7|54.98|
|Accent|26.17|−15.0|−1.7|54.98|
|Clean|25.52|−15.0|−1.7|54.98|
|Portrait|142.39|−15.0|−1.7|54.98|

## Independent annotations

For each completed run, add annotations.json next to result.json. Its sha256 must match the approved source. Set eligible to the adjudicated boolean eligibility. Provide reviews from at least two distinct anonymous reviewer codes. Each has reviewer, bounds, onsets, sampled, preserved, reversal and placeholder fields. Bounds are objects with start and end in source milliseconds and a boolean usable, one per proposed moment up to three in rank order. Onsets map 1-based aligned.srt cue numbers to annotated source milliseconds. Sampled and preserved count evaluated frames and frames preserving the subject. Reversal and placeholder are booleans.

Run `python -m tools.quality report` locally. It aggregates WER by declared language, p95 onset error, preservation, weighted votes and source-level agreement. Each eligible source must have a common usable choice among reviewers. Missing annotations, incomplete runs, repeated source hashes and editorial failures are reported. Preference includes ties in the denominator and only counts comparisons with two distinct codes. Anonymous codes cannot prove independence. Keep one evaluation version per source to avoid ambiguity. Audit missing evidence before interpreting any percentage.

Gate 4 targets 60 licensed sources across six niches, at least 80% usable top-three coverage, 70% revised preference, 95% subject preservation, p95 onset error at most 250 ms, zero placeholders or major reversals and a warm 1-hour to three 45-second export trial within 30 minutes. The current report has zero sources and null scores. No field trial or release authority follows from this tool.

A follow-up run of the same engineering portrait decisions used an opaque crop resize and took 20.06 s. The revised export retained −15 LUFS, −1.7 dBTP and 54.98 ms stream duration delta. The two single-run timings include different background load.
