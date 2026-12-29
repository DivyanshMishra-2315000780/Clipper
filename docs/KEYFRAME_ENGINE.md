# Keyframes and transitions

Keys use clip-relative milliseconds. Select a property in the inspector, move the playhead, supply the target value and use Set key. Click a stored key to return to its time. The left key governs each interval. Endpoint values hold outside the keyed interval. Curves include linear, quadratic in and out, smoothstep in-out, hold and cubic Bézier with four editable controls from zero to one. Cubic time inversion uses 18 bisection steps. Unknown, duplicate, out-of-range or unordered keys fail validation.

Position and crop anchors are percentages. Rotation uses degrees clockwise. Scale, opacity, saturation, blur and gain have individual bounds. The same evaluator drives stills and export. Crop needs fill mode. Sound uses separate gain sampling.

The hard cut, dissolve, black or white entrance, slides from either side, smooth zoom, horizontal reveal, defocus and whip use existing clip duration. Fade durations cannot exceed available handles. Dissolve over a lower overlapping source for a cross dissolve. A fade to an empty canvas reveals black. These are clip entrances and exits. They do not automatically trim or synthesize adjacent handles.

All ten entry modes were saved and reopened in a square project, rendered, then compared at 125 ms into each 500 ms clip. Native decoded MP4 channel error was below 4 for every sampled entry. Match assistance analyzes the untransformed outgoing frame and up to 17 candidate source positions at 125 ms steps within ±1 second, using 40×24 mean absolute color difference. It leaves source time unchanged until Apply. It does not infer semantic continuity.
