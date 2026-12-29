# Browser preview and export parity

Check the V3 Multitrack route with a built frontend, Chrome, FFprobe and FFMPEG on the test path. Run `node tests/browser/parity.mjs`, then `python tests/compare_frames.py`. The harness launches its own loopback library and creates a signal from the original flight study and seeded pink noise. It uploads the second study independently. No original media leaves the library.

The draft endpoint and encoder use the same frame index, PTS sampling, affine placement, opacity, saturation, crop, title raster and entry math. The browser loads those stills during background rendering. After reload the test seeks the actual exported MP4, draws both browser-decoded surfaces at native size to canvas and saves the results. The playback surface is the exact download. Controls and CSS scaling are outside the pixel comparison.

Limits per frame are equal 1920×1080 dimensions, mean absolute channel error below 6 on 0–255, PSNR above 30 dB, local luma SSIM above 0.95, and green marker centroid drift under 3 px. Caption threshold is 400 bright pixels in the isolated cue region, only from 500 ms inclusive to 2000 ms exclusive. The saved Unicode cue, onset and Bézier easing are also checked. Explicit BT.709 matrix conversion reduced worst mean error from 4.82 to 1.84 in Chrome.

|ms|Mean error|PSNR dB|SSIM|Marker drift px|Cue pixels|
|---:|---:|---:|---:|---:|---:|
|0|1.60|41.01|.9826|.123|0|
|500|1.81|39.04|.9784|.042|3486|
|750|1.83|38.70|.9774|.029|3486|
|1250|1.84|38.71|.9781|.056|3905|
|2000|1.81|39.10|.9767|.046|0|
|2250|1.62|40.85|.9816|.059|0|

![Actual browser frames with the preview on the left and decoded MP4 on the right](verification/v3/pairs.jpg)

[Full measurements and output digest](verification/v3/comparison.json). A 2.5 s sample used source offsets, a rotated moving insert, reveal, fade, keyed position, a shape, Hindi word accents with Nirmala UI, letter spacing, saturation, two audio lanes and gain automation. Both stream starts and lengths matched. JS heap samples ranged from 5.50 to 26.08 MB over two passes. This short run cannot rule out sustained leaks.

The test verifies consistency. Linguistic shaping, aesthetic framing, font availability across operating systems, exhaustive wrap cases, variable-frame-rate media, long lip sync and all possible transition combinations still need review. The legacy Timeline editor retains its own preview and FFmpeg path.
