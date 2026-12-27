# Local editor archive verification

Use the isolated Windows setup in [login verification](gate-2-login.md) with FFmpeg, FFprobe and the real local tiny Whisper weights as specified in [test results](../TEST_RESULTS.md). Run `python -m pytest -q --durations=4` with the PostgreSQL and Chrome flags. The editor acceptance test adds two import passes only when CLIPPER_TEST_PG_BIN is set.

- The editor generated the one-hour source and spoken multi-scene fixture in isolated storage. SQLite backup and two passes mapped two sources, three shorts, one long-form project and two historical publication links. All 34 asset references resolved to 30 distinct private objects totaling 158,489,924 bytes in this run. Four empty platform slots yielded zero imported accounts. Neither publication was assigned.
- The separate one-second FFmpeg fixture reused a legacy ID for two project types and reused the same video across files. Ten references produced six objects plus one missing thumbnail. Verified edited captions, chapters, unverified rights, account pause and reconnection, cross-workspace separation, drift rollback and preservation of damaged objects.
- A copied archive passed verification from its retained digest alone. A mismatched workspace, invalid digest path and truncated restore failed as expected. Four foundation tests passed in 13.78s with this extra recovery coverage.
- All results are local. This is an integrity exercise on synthetic editor output. It does not verify a production database restore, live issuer, hosted object permissions, cutover, delivery or rights clearance.
