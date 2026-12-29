# Media resource policy

Settings → Background processing persists the local policy via /api/system/media-budget. A condition variable gates heavy local FFmpeg processes and the assembly encoder. Changes apply at the next acquisition. Existing jobs drain normally. Each process has its own limits. Hosted publishing does not acquire this semaphore.

|Mode|x264 threads|Faster Whisper CPU threads|Concurrent slots|
|---|---:|---:|---:|
|Maximum responsiveness|2|2|1|
|Balanced, default|6|4|1|
|Maximum rendering throughput|10|8|2|
|Custom|1–16|1–12|1–3|

Clamp against available logical CPUs. Filter pools are limited to three threads, input codecs to two by default. Windows media processes use below-normal priority outside throughput. Speech model cache includes the effective thread budget. Thread limits are per codec or pool, not per process. Native overhead remains. The assembly enforces a second limit on visible sources. Abandoned browser frame requests are aborted, and two preview computations may run per server. In-flight server work may still complete.

At admission, balanced encoding backs off to at most three threads on a CPU reading of at least 90%. Available RAM below the smaller of 2 GiB or 12% of system memory reduces new work to one slot and at most two encoder threads. This is admission control only. Running processes retain their budget. Telemetry failure falls back to configured ceilings. The performance table isolates the configured ceilings before this guard was added. Cross-process admission, global inference scheduling and hardware encoder selection are open. See [load results](V3_PERFORMANCE_RESULTS.md).
