# Mixing and export checks

Video and audio tracks can both carry source sound. Mute takes precedence over solo. Added video is initially muted. Scrub audio previews the selected source around the playhead. The source waveform endpoint reduces 8 kHz mono samples into peak bins, each tile spanning up to 60 s. Zoom and scroll for further tiles. At most six tiles per visible part are mounted together.

FFmpeg trims and adjusts tempo before equalization. Dialogue uses a high-pass and presence boost. Noise reduction, bass, treble and compression are optional. Stereo float audio is memory mapped at 48 kHz. The mixer processes 20 ms blocks, applies gain automation at approximately 2 ms intervals, multiplies fades, and ducks designated beds in response to the dialogue bus. For a crossfade overlap two clips with complementary in and out times. The scratch estimate must fit 8 GiB and half of available disk. Original media is unchanged.

The optional single-pass loudness filter targets −14 LUFS and −1.8 dBTP. The limiter uses 0.8 linear amplitude. Exports use AAC at 192 kb/s. FFprobe checks stream presence, start and duration deltas within 80 ms. EBU R128 measurements are taken after encoding. The speech indicator requires −16 to −12 LUFS and peak no higher than −1 dBTP. Failure of that advisory indicator is recorded. It does not silently certify an export for publication.

The original audible pink-noise test used two tracks, tempo, EQ, ducking, compression and gain keys. Result −14.1 LUFS, −5.6 dBTP, both streams 2.500 s with zero measured start or duration delta. This is a container check. A perceptual lip-sync test and listening panel remain open.
