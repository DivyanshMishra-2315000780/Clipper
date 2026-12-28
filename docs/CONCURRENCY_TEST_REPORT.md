# Gate 3 local concurrency report

Ran on Windows with PostgreSQL 17.12, SQLAlchemy, restricted connections and three publisher threads. Each trial used a new workspace, three separately encrypted synthetic grants, three distinct due assets, three channels and one shared project quota. The provider was an in-process barrier and receipt simulator. The measured transfer covers entry to simulated acceptance, including a database checkpoint. No YouTube traffic or bandwidth was measured.

[Raw trials and PostgreSQL counters](verification/gate-3-trials.json) include the first 100-trial run and the separate stall. Set CLIPPER_BENCHMARK=1 and run `python -m pytest -q -s tests/tenant/test_distribution.py -k 100_trials`. Retain the overlap.json path printed at completion.

|Metric|Observed|
|---|---|
|100 trials|300 private confirmations in 28.025 seconds including setup and verification per workspace, 10.70 simulated transfers/s|
|Start spread|Mean 13.41 ms, p95 16.43 ms, maximum 255.18 ms against 5000 ms|
|Overlap|100/100, minimum 18.81 ms across all three transfers|
|Latest start after due per trial|Mean 139.36 ms, p95 184.29 ms, worst 501.15 ms including admission|
|Early starts, cross-channel credentials, duplicates, retries|Zero observed in baseline trials|
|Machine CPU between trials|Mean 18.88%, peak sampled 55.2% including other processes|
|Python test process RSS|Peak sample 95.12 MiB, excludes PostgreSQL and other processes|
|PostgreSQL after 100 trials|4 backends, 15,177,395 bytes, 2,664 commits, 2 rollbacks, 368 block reads and 432,823 hits. Cumulative cluster test database counters include provisioning|
|Separate real-time stall|A 90.088s, B 0.038s, C 0.037s from earliest transfer start. B and C reached confirmed while A was transferring|
|Concurrent FFmpeg encode|Two-thread 720p H.264 encode still running when all three completed. Start spread 11.34 ms, overlap 34.44 ms|
|Recovery|Expired transfer lease to unknown took 1.66 ms inside the recovery transaction after forced expiry. Real defaults are 90s lease and 20s renewal. Reconciliation used the accepted receipt without another upload|

Additional automated cases include duplicate claims from eight threads, stale fences, expired and revoked grants, Retry-After, injected worker interruption, reconnecting a database pool with persistent schedule and pause, accepted response loss, post-claim cancellation, revoked eligibility, mid-flight emergency stop, tenant denial, shared project capacity, DST and late slots. Faults are injected at the provider boundary. The worker interruption uses a BaseException and explicit lease expiry. The pool restart is not a host failure. No real uploads, public posts, staged soak or three-channel private provider proof.

## Repeat with the integrated operator API

[Raw repeat](verification/gate-3-repeat.json) passed 100/100 overlaps. Three hundred confirmations in 11.442s, 26.22 simulated transfers/s. Mean spread 4.63 ms, p95 7.38 ms, max 10.76 ms. Minimum overlap 6.73 ms. Latest start p95 76.33 ms from due. Zero early sends, duplicate acceptances, retries or credential errors. Mean machine CPU 27.70%, peak sampled 71.5%, peak Python RSS 128.90 MiB. Database counters included 2,589 commits, 2 rollbacks, 372 reads, 443,092 hits and 15,849,139 bytes. A stalled 90.056s. B and C reached simulated acceptance in 9.66 and 9.48 ms. Two-thread concurrent FFmpeg spread 6.34 ms.

A spawned Python worker exited abruptly after persisting an independent synthetic receipt. The other channels completed. The replacement waited through actual lease expiry and reconciled after 90.496s from observed process exit. No second A upload occurred. A separate stop after provider acceptance retained the remote ID and kept the outcome unknown until resumption and reconciliation.

## Full regression run

[Final raw sample](verification/gate-3-regression.json) covers another 100 trials in the complete 55-test Python suite. All 300 simulated private confirmations passed with 100 overlaps, no early sends, no retries, no duplicates and no wrong credentials. The 100-trial interval was 11.154s (26.90 simulated confirmations/s). Start spread p95 was 7.85 ms, max 19.12 ms. Latest start after due p95 was 82.45 ms. Minimum overlap was 6.61 ms. Mean machine CPU sample was 22.60% and peak test-process RSS sample was 128.77 MiB. In the separate 90-second stall, A reached simulated acceptance in 90.048s and B and C in 12.83 and 12.64 ms respectively. Both healthy lanes reached confirmed before A. These are test fixture timings only.
