# V3 concurrent editing measurements

Local Windows laptop, Core i9-13900H, 20 logical processors, about 34 GB RAM, integrated Iris Xe. Chrome headless 1366×850. Five runs per column. Each cell gives the median / nearest-rank 95th percentile across trials. With five samples p95 is the maximum. Raw [counter samples](verification/v3/load.json).

|Measure|V2 automatic|Responsive|Balanced|Throughput|Custom|
|---|---|---|---|---|---|
|Animation callbacks/s|60.17 / 60.34|60.21 / 60.35|60.19 / 60.31|60.28 / 60.31|60.1 / 60.28|
|Video presentation callbacks/s|23.86 / 23.92|23.89 / 24.23|24.22 / 24.27|23.91 / 24.26|23.9 / 24.2|
|Frame interval p95 ms|16.9 / 17|17 / 17|17 / 17|16.9 / 17|17 / 17|
|Pointer queue p95 ms|15.9 / 17.5|17.2 / 17.4|16.7 / 17.3|16.1 / 17.6|16.9 / 17.3|
|Total frames|68 / 68|67 / 68|67 / 68|68 / 68|67 / 68|
|Dropped frames|0 / 0|0 / 0|0 / 0|0 / 0|0 / 0|
|Long-task sum ms|0 / 0|0 / 0|0 / 0|0 / 0|0 / 0|
|JS heap MB|8.59 / 9.71|9.06 / 11.02|8.05 / 8.84|8.6 / 9.95|6.65 / 11.3|
|System CPU %|100 / 100|18.8 / 21.85|38.8 / 40.7|91.2 / 92.9|38.3 / 42.6|
|Combined encode CPU %|1760.6 / 1784|198 / 203|526.65 / 529.75|1524.7 / 1538.1|539.5 / 546.6|
|Encode RSS MiB|1800.04 / 1814.82|351.1 / 351.39|427.28 / 427.42|1000.71 / 1001.7|740.48 / 740.91|
|Encode threads|182 / 182|16 / 16|22 / 22|52 / 52|38 / 38|
|API CPU %|2.2 / 2.3|0 / 0|0 / 0|0 / 4.25|0 / 0|
|API threads|28 / 34|30 / 34|27 / 34|30 / 34|28 / 30|
|System RAM %|65.5 / 65.6|60.5 / 61.1|60.6 / 60.8|62.3 / 62.5|61.6 / 61.7|
|Host I/O MB/s|0.69 / 1.65|0.56 / 1.1|0.6 / 0.66|0.57 / 1.1|0.56 / 0.64|
|Simultaneous processes|2 / 2|1 / 1|1 / 1|2 / 2|2 / 2|

V2 production timeline playing a 24 fps original animation throughout both blocks. First five runs with automatic FFmpeg settings. Then rotate the four policies each round with the same source, filter and codec. Two background 1080p libx264 encodes to null in baseline and in parallel modes. One in serial modes. Custom used 3 encoder, 3 speech and 2 parallel. Each pressure process is stopped after the timed sample, so this measures contention rather than throughput. Per-process group CPU uses 100% per logical core. Process counters summarize 250 ms samples over four seconds, system disk includes other applications. Browser samples cover 2.8 seconds after warmup. Pointer timing measures dispatch delay, excluding paint. requestVideoFrameCallback indicates presentation submissions, not physical display refresh. Total frames includes any dropped frames. No WebGL context on this route, no inference job in this workload, no usable GPU counter recorded.

All tested modes cleared 45 callbacks/s. Baseline also cleared it. The earlier 24.6 callbacks/s did not reproduce under this workload. The reduction in CPU saturation, thread count and memory is measurable. These results cannot assign a cause to the earlier slowdown or guarantee frame rate when doing full analysis. No new landing LCP comparison inferred.

Run tests/browser/load.mjs with output name and mode names, using CLIPPER_TEST_PYTHON, FFMPEG and the optional LOAD_ROOT for the frozen build. Run baseline separately. See tests/perf_load.py for sampling and encoder policy.

## Follow-up observations

The 40.24 s portrait case initially took 142.39 s. Rounding the 16:9 crop to integer pixels caused a scale discrepancy greater than one output pixel, forcing a full-frame BGRA affine warp and alpha blend. Centered opaque fills without rotation, zoom or active masking now resize directly to the canvas. The same project rendered in 20.06 s on a later run. These are single observations with different background load. An edge-coverage regression and the shared frame tests passed.

CPU pressure and memory admission guards were added after the controlled measurements and tested with injected host readings. No automated feedback speedup is inferred. A separate tiny-model speech run saw 6–17 Python process threads including native pools, peak CPU 404.5% across cores and 294.39 MiB peak resident memory.
