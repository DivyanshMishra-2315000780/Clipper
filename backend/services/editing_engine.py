"""Speaker-First & Action-Aware FFmpeg Video Editing Engine + Automated Quality Review."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.config import settings
from backend.services.shot_planner import build_shot_plan
from backend.services.subtitle_engine import generate_subtitles
from backend.utils.ffmpeg_helper import (
    detect_silences,
    escape_ffmpeg_filter_path,
    probe_video,
    run_ffmpeg,
    synthesize_ambient_bed,
    synthesize_whoosh_sfx,
)
from backend.utils.vision_helper import detect_faces_in_frame

EDITING_STYLES: Dict[str, Dict[str, Any]] = {
    "podcast": {
        "label": "Podcast Style",
        "eq": "eq=contrast=1.06:saturation=1.08:brightness=0.01",
        "dynamic_zoom": True,
        "zoom_amount": 0.04,
        "remove_silences": True,
        "silence_threshold": 0.85,
        "music_volume": 0.06,
        "use_sfx": False,
    },
    "gaming": {
        "label": "Gaming Style",
        "eq": "eq=contrast=1.10:saturation=1.20:brightness=0.02",
        "dynamic_zoom": True,
        "zoom_amount": 0.06,
        "remove_silences": True,
        "silence_threshold": 0.65,
        "music_volume": 0.09,
        "use_sfx": True,
    },
    "educational": {
        "label": "Educational Style",
        "eq": "eq=contrast=1.04:saturation=1.05:brightness=0.02",
        "dynamic_zoom": False,
        "zoom_amount": 0.0,
        "remove_silences": True,
        "silence_threshold": 0.75,
        "music_volume": 0.05,
        "use_sfx": False,
    },
    "cinematic_storytelling": {
        "label": "Cinematic Storytelling",
        "eq": "eq=contrast=1.09:saturation=0.97:brightness=-0.01",
        "dynamic_zoom": True,
        "zoom_amount": 0.035,
        "remove_silences": False,
        "silence_threshold": 1.3,
        "music_volume": 0.11,
        "use_sfx": True,
    },
    "entertainment": {
        "label": "Entertainment Style",
        "eq": "eq=contrast=1.08:saturation=1.16:brightness=0.02",
        "dynamic_zoom": True,
        "zoom_amount": 0.05,
        "remove_silences": True,
        "silence_threshold": 0.70,
        "music_volume": 0.08,
        "use_sfx": True,
    },
    "motivational": {
        "label": "Motivational Style",
        "eq": "eq=contrast=1.11:saturation=1.05:brightness=0.0",
        "dynamic_zoom": True,
        "zoom_amount": 0.05,
        "remove_silences": True,
        "silence_threshold": 0.90,
        "music_volume": 0.12,
        "use_sfx": True,
    },
    "commentary": {
        "label": "Commentary Style",
        "eq": "eq=contrast=1.05:saturation=1.07:brightness=0.01",
        "dynamic_zoom": False,
        "zoom_amount": 0.025,
        "remove_silences": True,
        "silence_threshold": 0.75,
        "music_volume": 0.05,
        "use_sfx": False,
    },
}


def track_subject_x_and_faces(
    video_path: Path,
    start_time: float,
    end_time: float,
) -> Tuple[float, List[List[float]]]:
    """Track speaker/face horizontal position for fallback vertical cropping."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return 0.5, []

    span = max(1.0, end_time - start_time)
    n_samples = min(14, max(4, int(span / 3.0)))
    xs: List[float] = []
    face_boxes: List[List[float]] = []

    for i in range(n_samples):
        t = start_time + (i + 0.5) * (span / n_samples)
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        h, w = frame.shape[:2]
        small_w = 400
        scale = small_w / max(1, w)
        small = cv2.resize(frame, (small_w, max(1, int(h * scale))))
        faces = detect_faces_in_frame(small)
        sh, sw = small.shape[:2]
        if len(faces) > 0:
            fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
            cx = (fx + fw / 2.0) / sw
            xs.append(cx)
            face_boxes.append([round(fx / sw, 3), round(fy / sh, 3), round(fw / sw, 3), round(fh / sh, 3)])

    cap.release()
    if xs:
        center_x = float(np.median(xs))
        return max(0.18, min(0.82, center_x)), face_boxes
    return 0.5, []


def _compute_keep_segments(
    raw_clip_path: Path,
    duration: float,
    min_silence_gap: float,
) -> Tuple[List[Tuple[float, float]], Callable[[float, float], Optional[Tuple[float, float]]]]:
    """Find non-silent speech intervals to keep and build a subtitle time-remapper."""
    try:
        silences = detect_silences(raw_clip_path, noise_db=-33.0, min_duration=min_silence_gap)
    except Exception:
        silences = []

    if not silences:
        return [(0.0, duration)], lambda s, e: (s, e)

    pad = 0.14
    keep: List[Tuple[float, float]] = []
    cursor = 0.0
    for sil_s, sil_e in silences:
        cut_s = max(cursor, sil_s + pad)
        cut_e = min(duration, sil_e - pad)
        if cut_e - cut_s >= 0.55:
            if cut_s > cursor + 0.15:
                keep.append((round(cursor, 3), round(cut_s, 3)))
            cursor = cut_e
    if duration - cursor > 0.15:
        keep.append((round(cursor, 3), round(duration, 3)))

    if not keep or sum(e - s for s, e in keep) < max(20.0, duration * 0.65):
        return [(0.0, duration)], lambda s, e: (s, e)

    offsets: List[Tuple[float, float, float]] = []
    acc = 0.0
    for ks, ke in keep:
        offsets.append((ks, ke, acc))
        acc += ke - ks

    def remap(s: float, e: float) -> Optional[Tuple[float, float]]:
        mid = (s + e) / 2.0
        for os_, oe_, ns in offsets:
            if os_ <= mid <= oe_:
                new_s = ns + max(0.0, s - os_)
                new_e = ns + min(oe_ - os_, max(0.08, e - os_))
                return (round(new_s, 3), round(max(new_s + 0.06, new_e), 3))
        for os_, oe_, ns in offsets:
            if abs(mid - os_) < 0.25:
                return (round(ns, 3), round(ns + max(0.08, e - s), 3))
        return None

    return keep, remap


def _pick_bgm_file(duration: float) -> Optional[Path]:
    dirs = settings.ensure_directories()
    music_dir = dirs["music"]
    user_tracks = [p for p in music_dir.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac")]
    if user_tracks:
        return user_tracks[0]
    default_bed = music_dir / "ambient_bed_auto.wav"
    if not default_bed.exists():
        synthesize_ambient_bed(default_bed, duration=max(35.0, duration + 5.0))
    return default_bed


def _get_whoosh_file() -> Path:
    dirs = settings.ensure_directories()
    sfx = dirs["audio"] / "whoosh_auto.wav"
    if not sfx.exists():
        synthesize_whoosh_sfx(sfx)
    return sfx


def _build_shot_video_filter(
    shot: Dict[str, Any],
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    style: Dict[str, Any],
) -> str:
    """Build exact FFmpeg crop/scale/pad filter for a single planned shot."""
    mode = shot.get("crop_mode", "speaker_face")
    box = shot.get("crop_box") or [0.5, 0.5, 1.0, 1.0]
    purpose = shot.get("narrative_purpose", "development")

    if mode == "board_or_screen" and len(box) == 4:
        # Crop cleanly around the detected board/screen box [x, y, w, h] with margin, then fit into 9:16
        bx, by, bw, bh = box
        # Only interpret as [x,y,w,h] top-left box when bw < 0.95
        cx = max(0.15, min(0.85, bx + bw / 2.0))
        cy = max(0.15, min(0.85, by + bh / 2.0))
        cw = max(2, int(round(min(src_w, max(src_w * 0.48, src_w * bw * 1.18)))) // 2 * 2)
        ch = max(2, int(round(min(src_h, max(src_h * 0.55, src_h * bh * 1.18)))) // 2 * 2)
        x0 = max(0, min(src_w - cw, int(round(cx * src_w - cw / 2.0))))
        y0 = max(0, min(src_h - ch, int(round(cy * src_h - ch / 2.0))))
        return (
            f"crop={cw}:{ch}:{x0}:{y0},"
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:0x090D16,setsar=1"
        )

    if mode == "wide_letterbox":
        return (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:0x090D16,setsar=1"
        )

    # speaker_face or secondary_face -> vertical 9:16 crop centered on speaker's face (cx, cy)
    cx = float(box[0]) if box else 0.5
    cy = float(box[1]) if len(box) > 1 else 0.5
    cx = max(0.14, min(0.88, cx))
    cy = max(0.16, min(0.84, cy))
    target_aspect = 9.0 / 16.0
    src_aspect = src_w / max(1, src_h)

    if shot.get("is_stacked") and src_aspect > target_aspect:
        # Isolate the single speaker webcam vertically instead of slicing across stacked cams
        crop_h = max(2, int(round(src_h * 0.50)) // 2 * 2)
        crop_w = max(2, int(round(crop_h * target_aspect)) // 2 * 2)
        crop_x = max(0, min(src_w - crop_w, int(round(cx * src_w - crop_w / 2.0))))
        crop_y = max(0, min(src_h - crop_h, int(round(cy * src_h - crop_h / 2.0))))
    elif src_aspect > target_aspect:
        crop_h = src_h
        crop_w = max(2, int(round(src_h * target_aspect)) // 2 * 2)
        crop_x = max(0, min(src_w - crop_w, int(round(cx * src_w - crop_w / 2.0))))
        crop_y = 0
    else:
        crop_w = src_w
        crop_h = max(2, min(src_h, int(round(src_w / target_aspect)) // 2 * 2))
        crop_x = 0
        crop_y = max(0, (src_h - crop_h) // 3)

    filters = [f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y}", f"scale={out_w}:{out_h}:flags=lanczos"]
    # Purposeful subtle zoom ONLY on hook or climax shots
    if style.get("dynamic_zoom") and purpose in ("hook", "climax"):
        z = float(style.get("zoom_amount", 0.04))
        filters.append(
            f"scale=w='trunc(iw*(1+{z}*abs(sin(t*0.35)))/2)*2':h='trunc(ih*(1+{z}*abs(sin(t*0.35)))/2)*2':eval=frame,"
            f"crop={out_w}:{out_h}"
        )
    filters.append("setsar=1")
    return ",".join(filters)


def run_quality_review(
    rendered_path: Path,
    shot_plan: Dict[str, Any],
    subtitle_res: Dict[str, Any],
    min_dur: float = 20.0,
    max_dur: float = 120.0,
) -> Dict[str, Any]:
    """Automated Quality Review verifying duration, streams, shot plan integrity, and subtitle sync."""
    checks: List[Dict[str, Any]] = []
    warnings: List[str] = []

    exists_ok = rendered_path.is_file() and rendered_path.stat().st_size > 10_000
    checks.append({"name": "output_file_integrity", "passed": exists_ok})

    info = probe_video(rendered_path) if exists_ok else {"duration_seconds": 0.0, "has_audio": False, "width": 0, "height": 0}
    dur = float(info.get("duration_seconds") or 0.0)
    dur_ok = min_dur - 1.0 <= dur <= max_dur + 1.0
    checks.append({"name": "duration_policy_20_120s", "passed": dur_ok, "value": round(dur, 2)})
    if not dur_ok:
        warnings.append(f"Rendered duration {dur:.1f}s is outside target {min_dur}-{max_dur}s range.")

    audio_ok = bool(info.get("has_audio"))
    checks.append({"name": "audio_stream_present", "passed": audio_ok})

    plan_ok = bool(shot_plan.get("valid")) and len(shot_plan.get("shots", [])) >= 1
    checks.append({"name": "shot_plan_validated", "passed": plan_ok, "shots": len(shot_plan.get("shots", []))})
    for iss in shot_plan.get("issues", []):
        warnings.append(iss)

    cues = subtitle_res.get("cues", [])
    sub_sync_ok = all(c["end"] <= dur + 0.45 and c["start"] >= 0.0 for c in cues) if cues else True
    checks.append({"name": "subtitle_speech_sync", "passed": sub_sync_ok, "cue_count": len(cues)})
    uncertain_count = sum(1 for c in cues if c.get("uncertain"))
    if uncertain_count > 0:
        warnings.append(f"{uncertain_count} subtitle cue(s) flagged as low ASR confidence; review recommended.")

    passed = all(c["passed"] for c in checks)
    return {
        "passed": passed,
        "duration_seconds": round(dur, 2),
        "resolution": f"{info.get('width', 0)}x{info.get('height', 0)}",
        "checks": checks,
        "warnings": warnings,
    }


def render_short_clip(
    clip_id: str,
    source_video: Path,
    start_time: float,
    end_time: float,
    segments: List[Dict[str, Any]],
    editing_style: str = "podcast",
    subtitle_preset: str = "viral_podcast",
    subtitle_config: Optional[Dict[str, Any]] = None,
    custom_cues: Optional[List[Dict[str, Any]]] = None,
    domain: str = "general",
    narrative_breakdown: Optional[Dict[str, Any]] = None,
    quality: str = "1080p",
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Generate & validate shot plan, render shot-by-shot 9:16 edit, enhance audio, and burn subtitles."""
    dirs = settings.ensure_directories()
    style = EDITING_STYLES.get(editing_style, EDITING_STYLES["podcast"])
    src_info = probe_video(source_video)
    src_w = src_info["width"] or 1920
    src_h = src_info["height"] or 1080
    has_audio = src_info.get("has_audio", True)

    out_w, out_h = (720, 1280) if quality == "720p" else (1080, 1920)
    raw_duration = max(5.0, end_time - start_time)

    # Step 1: Build and validate contextual Shot Plan BEFORE rendering
    if progress_cb:
        progress_cb(12.0, "Planning speaker-first & context-aware shot sequence...")
    shot_plan = build_shot_plan(
        source_video=source_video,
        start_time=start_time,
        end_time=end_time,
        segments=segments,
        domain=domain,
        editing_style=editing_style,
        narrative_breakdown=narrative_breakdown,
    )
    if not shot_plan["valid"]:
        raise RuntimeError(f"Shot plan validation failed: {'; '.join(shot_plan['issues'])}")

    # Step 2: Cut raw source clip window
    if progress_cb:
        progress_cb(25.0, "Extracting source window & preserving audio clarity...")
    raw_clip = dirs["clips"] / f"{clip_id}_raw.mp4"
    run_ffmpeg(
        [
            "-ss",
            f"{start_time:.3f}",
            "-i",
            str(source_video),
            "-t",
            f"{raw_duration:.3f}",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(raw_clip),
        ]
    )

    # Step 3: Execute Shot-by-Shot framing from validated Shot Plan
    if progress_cb:
        progress_cb(48.0, f"Rendering {len(shot_plan['shots'])} planned shot(s) with speaker/object framing...")

    shots = shot_plan["shots"]
    v_parts: List[str] = []
    a_parts: List[str] = []
    for sh in shots:
        cs = max(0.0, float(sh["clip_start"]))
        ce = min(raw_duration, float(sh["clip_end"]))
        if ce <= cs + 0.05:
            continue
        out_i = len(v_parts)
        shot_vf = _build_shot_video_filter(sh, src_w, src_h, out_w, out_h, style)
        v_parts.append(f"[0:v]trim=start={cs:.3f}:end={ce:.3f},setpts=PTS-STARTPTS,{shot_vf}[sv{out_i}]")
        if has_audio:
            a_parts.append(f"[0:a]atrim=start={cs:.3f}:end={ce:.3f},asetpts=PTS-STARTPTS[sa{out_i}]")

    if not v_parts:
        v_parts = [f"[0:v]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:0x090D16[sv0]"]
        if has_audio:
            a_parts = ["[0:a]anull[sa0]"]

    n_valid = len(v_parts)
    v_cat = "".join(f"[sv{i}]" for i in range(n_valid))
    if has_audio and len(a_parts) == n_valid:
        a_cat = "".join(f"[sa{i}]" for i in range(n_valid))
        fc = ";".join(v_parts + a_parts) + f";{v_cat}concat=n={n_valid}:v=1:a=0[shotv];{a_cat}concat=n={n_valid}:v=0:a=1[shota]"
        maps = ["-map", "[shotv]", "-map", "[shota]"]
    else:
        fc = ";".join(v_parts) + f";{v_cat}concat=n={n_valid}:v=1:a=0[shotv]"
        maps = ["-map", "[shotv]"]

    staged_clip = dirs["clips"] / f"{clip_id}_staged.mp4"
    run_ffmpeg(
        [
            "-i",
            str(raw_clip),
            "-filter_complex",
            fc,
            *maps,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-c:a",
            "aac",
            str(staged_clip),
        ]
    )

    # Step 4: Natural jump cuts for excessive dead air (> silence_threshold) while keeping story rhythm
    working_clip = staged_clip
    time_remap = lambda s, e: (s, e)
    final_duration = raw_duration

    if style["remove_silences"] and has_audio:
        keep_segs, time_remap = _compute_keep_segments(staged_clip, raw_duration, style["silence_threshold"])
        if len(keep_segs) > 1 or (len(keep_segs) == 1 and (keep_segs[0][1] - keep_segs[0][0]) < raw_duration - 0.8):
            jv_parts = []
            ja_parts = []
            for idx, (ks, ke) in enumerate(keep_segs):
                jv_parts.append(f"[0:v]trim=start={ks}:end={ke},setpts=PTS-STARTPTS[jv{idx}]")
                ja_parts.append(f"[0:a]atrim=start={ks}:end={ke},asetpts=PTS-STARTPTS[ja{idx}]")
            jv_cat = "".join(f"[jv{i}]" for i in range(len(keep_segs)))
            ja_cat = "".join(f"[ja{i}]" for i in range(len(keep_segs)))
            jfc = ";".join(jv_parts + ja_parts) + f";{jv_cat}concat=n={len(keep_segs)}:v=1:a=0[outv];{ja_cat}concat=n={len(keep_segs)}:v=0:a=1[outa]"
            jump_clip = dirs["clips"] / f"{clip_id}_jump.mp4"
            run_ffmpeg(
                [
                    "-i",
                    str(staged_clip),
                    "-filter_complex",
                    jfc,
                    "-map",
                    "[outv]",
                    "-map",
                    "[outa]",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "18",
                    "-c:a",
                    "aac",
                    str(jump_clip),
                ]
            )
            working_clip = jump_clip
            final_duration = sum(e - s for s, e in keep_segs)

    # Step 5: Generate face & object safe animated word-by-word subtitles
    if progress_cb:
        progress_cb(68.0, "Synchronizing face/object-safe animated captions...")
    sub_res = generate_subtitles(
        clip_id=clip_id,
        segments=segments,
        clip_start=start_time,
        clip_end=end_time,
        preset_name=subtitle_preset,
        custom_config=subtitle_config,
        face_boxes=shot_plan.get("face_boxes", []),
        object_boxes=shot_plan.get("object_boxes", []),
        play_res=(out_w, out_h),
        time_remap_fn=time_remap,
        custom_cues=custom_cues,
    )
    ass_escaped = escape_ffmpeg_filter_path(sub_res["ass_path"])

    # Step 6: Color grading, voice clarity + loudness normalization, background music, and caption burn-in
    if progress_cb:
        progress_cb(82.0, "Finalizing color grade, voice clarity & final MP4 render...")

    final_clip = dirs["clips"] / f"{clip_id}_final.mp4"
    inputs = ["-i", str(working_clip)]
    filter_parts = [f"[0:v]{style['eq']},ass='{ass_escaped}'[vout]"]

    bgm_path = _pick_bgm_file(final_duration)
    sfx_path = _get_whoosh_file() if style["use_sfx"] else None

    if has_audio:
        voice_chain = (
            "[0:a]highpass=f=80,afftdn=nf=-25,"
            "equalizer=f=3000:width_type=h:width=1200:g=2.5,"
            "loudnorm=I=-14:TP=-1.5:LRA=11[voice]"
        )
        filter_parts.append(voice_chain)
        mix_inputs = ["[voice]"]
        idx_counter = 1

        if bgm_path and bgm_path.exists():
            inputs.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
            bgm_vol = style["music_volume"]
            filter_parts.append(
                f"[{idx_counter}:a]atrim=0:{final_duration:.3f},asetpts=PTS-STARTPTS,"
                f"volume={bgm_vol},afade=t=in:st=0:d=1.0,afade=t=out:st={max(0.5, final_duration-1.2):.3f}:d=1.2[bgm]"
            )
            mix_inputs.append("[bgm]")
            idx_counter += 1

        if sfx_path and sfx_path.exists():
            inputs.extend(["-i", str(sfx_path)])
            filter_parts.append(f"[{idx_counter}:a]volume=0.22[sfx]")
            mix_inputs.append("[sfx]")
            idx_counter += 1

        if len(mix_inputs) > 1:
            filter_parts.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=2[aout]")
        else:
            filter_parts.append("[voice]anull[aout]")
        audio_map = "[aout]"
    else:
        if bgm_path and bgm_path.exists():
            inputs.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
            filter_parts.append(f"[1:a]atrim=0:{final_duration:.3f},volume=0.18[aout]")
            audio_map = "[aout]"
        else:
            inputs.extend(["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"])
            filter_parts.append(f"[1:a]atrim=0:{final_duration:.3f}[aout]")
            audio_map = "[aout]"

    run_ffmpeg(
        [
            *inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[vout]",
            "-map",
            audio_map,
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(final_clip),
        ]
    )

    for temp_p in (staged_clip, working_clip):
        if temp_p != raw_clip and temp_p.exists():
            temp_p.unlink(missing_ok=True)

    quality_report = run_quality_review(final_clip, shot_plan, sub_res)
    return {
        "raw_clip_path": str(raw_clip),
        "edited_clip_path": str(final_clip),
        "subtitle_ass_path": sub_res["ass_path"],
        "subtitle_srt_path": sub_res["srt_path"],
        "subtitle_cues": sub_res["cues"],
        "duration": quality_report["duration_seconds"] or round(final_duration, 2),
        "face_boxes": shot_plan.get("face_boxes", []),
        "shot_plan": shot_plan["shots"],
        "editing_rationale": shot_plan["summary"],
        "quality_report": quality_report,
    }
