# Multitrack editing

In Shorts Studio select a source in Timeline editor, then open Multitrack. The primary source identifies a local project. Import timeline copies the latest saved single-source edit. It preserves the original revision. Older Timeline and Generated shorts entries remain available separately. Inspect the converted title, font and framing before export.

Save version appends a validated snapshot. Identical saves reuse a version. A stale base returns a conflict. Restore a version from the source bin and save to append it again. Closing a dirty page prompts for confirmation. Local undo holds 40 changes. A changed source file invalidates a saved render based on its file name, size and modification time. This is a change detector. The render worker also checks source bytes before and after encoding. Download review evidence for a further content check before offline admission. See [ADR 0007](adr/0007-local-assembly-and-private-previews.md).

|Capability|How to use it|Boundary|
|---|---|---|
|Source layers|Add video or audio beside a source. Extra video starts muted and inset.|Local imported files. Choose source in, length, fill and speed from 0.5 to 2.|
|Layering|Add text and shape layers. Move layers up or down. Later rows draw over earlier rows.|Hide affects picture. Mute and solo govern sound. Lock guards normal UI edits.|
|Timeline|Drag parts or enter start seconds. Give clips a shared group name to translate them together.|Snap targets boundaries and playhead. Ripple removes time and shifts later clips. Move into an earlier gap to close it. Find match cut compares the outgoing shot against neighboring valid in-points. Apply a suggestion explicitly.|
|Split and merge|Split a plain clip or join contiguous source ranges at the same speed.|Timed words, fades and keyframed clips require a separate edit.|
|Motion|Set property defaults, add keys, edit outgoing easing and cubic controls.|96 keys per property. Crop anchor is effective in fill mode.|
|Text|Choose Arial, Georgia or Nirmala UI, size, letter spacing, line gap and color. Plain titles accept up to four explicit lines. Import aligned captions and correct individual tokens.|Uses installed fonts. Only actual model word spans become timed words. Import adds a separate track.|
|Sound|Scrub selected source, adjust channel strips, gain keys, fades, master limiting and normalization.|Waveforms represent source peaks. To audition the mix use Render MP4.|
|Inspection|The frame at the playhead is computed by the actual compositor. Save, render, play and download the checked H.264 file.|Frame requests are debounced. Full-motion playback requires rendering.|
|Compare versions|Render two saved versions of one project, then open **Compare versions** in Monitor. Choose distinct revisions and use the shared playhead. Select Audio A or Audio B to hear one mix.|Desktop shows both pictures side by side. Narrow screens stack them. The shared transport stops at the end of the shorter cut. Native video clocks can drift. Use the rendered frame tests for precise inspection.|
|Delivery|Editorial votes and frame picks apply to generated shorts.|Assembly files are local exports. No automatic delivery or approval.|

## Capacity and recovery

Sequence format 2 uses half-open integer millisecond ranges. Playback at 24, 25 or 30 fps. 1920×1080, 1080×1920 or 1080×1080. Up to 60 minutes, 32 tracks, 128 source clips, 1,500 parts, 1,200 parts per track and 16 simultaneous layers. At most 4, 8 or 16 visible video layers in responsive, balanced or throughput modes. Custom allows twice the selected encoder budget up to 16. Save can preserve a version too large for the current playback mode. Change the budget before rendering.

The browser mounts horizontal clip windows and multiresolution waveform tiles. The library uses an eight-second proxy. Source readers seek on demand and release inactive clips. Long projects still require a complete export. The studio is local SQLite. PostgreSQL delivery assets remain isolated in the authenticated workspace.
