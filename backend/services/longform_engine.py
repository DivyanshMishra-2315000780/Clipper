"""Long-Form YouTube Video Engine (7-10m, 10-20m, 20-40m) with narrative reconstruction."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend.config import settings
from backend.database import db_session, get_app_setting, log_activity, utc_now_iso
from backend.services.editing_engine import EDITING_STYLES, _pick_bgm_file
from backend.services.subtitle_engine import generate_subtitles
from backend.services.thumbnail_metadata import _load_font, extract_best_frame, generate_thumbnail
from backend.utils.ffmpeg_helper import escape_ffmpeg_filter_path, probe_video, run_ffmpeg
from backend.utils.llm_client import llm_client

BRACKET_RANGES: Dict[str, Tuple[float, float]] = {
    "7-10": (420.0, 600.0),
    "10-20": (600.0, 1200.0),
    "20-40": (1200.0, 2400.0),
}


def _jaccard_similarity(a: str, b: str) -> float:
    sa = set(re.findall(r"[a-zA-Z0-9]{3,}", a.lower()))
    sb = set(re.findall(r"[a-zA-Z0-9]{3,}", b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _select_narrative_sections(
    segments: List[Dict[str, Any]],
    highlights: List[Dict[str, Any]],
    video_duration: float,
    target_min: float,
    target_max: float,
) -> List[Dict[str, Any]]:
    """Select coherent, non-repetitive narrative sections without ever artificially stretching."""
    if not segments:
        usable = min(video_duration, target_max)
        return [
            {
                "chapter_title": "Main Feature",
                "start_time": 0.0,
                "end_time": round(usable, 2),
                "summary": "Full coherent segment",
                "score": 80.0,
            }
        ]

    # Group transcript into ~45-90s logical narrative beats on sentence boundaries
    blocks: List[Dict[str, Any]] = []
    cur_start = segments[0]["start"]
    cur_texts: List[str] = []
    for idx, seg in enumerate(segments):
        cur_texts.append(seg["text"])
        dur = seg["end"] - cur_start
        ends_sentence = seg["text"].strip().endswith((".", "!", "?"))
        if (dur >= 55.0 and ends_sentence) or dur >= 95.0 or idx == len(segments) - 1:
            txt = " ".join(cur_texts).strip()
            # Score block using overlapping highlights + information density
            hl_boost = max(
                (h["ai_score"] for h in highlights if h["end_time"] >= cur_start and h["start_time"] <= seg["end"]),
                default=50.0,
            )
            words = len(re.findall(r"\w+", txt))
            density = min(25.0, words / max(1.0, dur) * 8.0)
            blocks.append(
                {
                    "start_time": round(cur_start, 2),
                    "end_time": round(seg["end"], 2),
                    "duration": round(seg["end"] - cur_start, 2),
                    "text": txt,
                    "score": round(hl_boost + density, 2),
                }
            )
            if idx + 1 < len(segments):
                cur_start = segments[idx + 1]["start"]
            cur_texts = []

    # Rank blocks, deduplicate repetitive sections, and re-sort chronologically for coherent storytelling
    ranked = sorted(blocks, key=lambda b: b["score"], reverse=True)
    chosen: List[Dict[str, Any]] = []
    total_dur = 0.0

    for blk in ranked:
        if total_dur >= target_max:
            break
        # Deduplicate repetitive content
        if any(_jaccard_similarity(blk["text"], c["text"]) > 0.55 for c in chosen):
            continue
        if total_dur + blk["duration"] <= target_max + 20.0 or total_dur < target_min:
            chosen.append(blk)
            total_dur += blk["duration"]

    # Always keep chronological narrative order
    chosen.sort(key=lambda b: b["start_time"])

    # Merge adjacent chosen blocks if gap < 4s to avoid jarring jump cuts
    merged: List[Dict[str, Any]] = []
    for blk in chosen:
        if merged and blk["start_time"] - merged[-1]["end_time"] <= 4.0:
            merged[-1]["end_time"] = blk["end_time"]
            merged[-1]["duration"] = round(merged[-1]["end_time"] - merged[-1]["start_time"], 2)
            merged[-1]["text"] += " " + blk["text"]
        else:
            merged.append(blk)

    for i, m in enumerate(merged):
        first_sent = re.split(r"(?<=[.!?])\s+", m["text"])[0]
        m["chapter_title"] = (first_sent[:48].rstrip(".,;:") if first_sent else f"Chapter {i + 1}")
    return merged


def _render_slate_card(
    out_mp4: Path,
    bg_frame: Optional[np.ndarray],
    heading: str,
    subheading: str,
    duration: float = 3.0,
    width: int = 1920,
    height: int = 1080,
) -> None:
    """Create a polished 16:9 intro/outro motion slate MP4 with silent audio track."""
    tmp_img = out_mp4.with_suffix(".png")
    if bg_frame is not None:
        rgb = cv2.cvtColor(bg_frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb).resize((width, height), Image.Resampling.LANCZOS)
        # Darken for clean motion graphic legibility
        overlay = Image.new("RGBA", (width, height), (10, 15, 28, 185))
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    else:
        img = Image.new("RGB", (width, height), (12, 18, 32))

    draw = ImageDraw.Draw(img)
    h_font = _load_font(64, bold=True)
    s_font = _load_font(34, bold=False)
    # Accent bar
    draw.rectangle([(120, height // 2 - 90), (132, height // 2 + 80)], fill=(245, 158, 11))
    draw.text((164, height // 2 - 80), heading[:58], font=h_font, fill=(248, 250, 252))
    draw.text((164, height // 2 + 20), subheading[:84], font=s_font, fill=(148, 163, 184))
    img.save(str(tmp_img))

    run_ffmpeg(
        [
            "-loop",
            "1",
            "-i",
            str(tmp_img),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-t",
            f"{duration:.2f}",
            "-vf",
            f"scale={width}:{height},fade=t=in:st=0:d=0.4,fade=t=out:st={max(0.5, duration-0.5):.2f}:d=0.5",
            "-r",
            "24",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-pix_fmt",
            "yuv420p",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(out_mp4),
        ]
    )
    tmp_img.unlink(missing_ok=True)


def _fmt_chapter_ts(sec: float) -> str:
    sec = max(0, int(sec))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def generate_longform_job(
    job_id: str,
    project_id: str,
    payload: Dict[str, Any],
    progress_cb: Callable[[float, str], None],
) -> Dict[str, Any]:
    """Build a complete coherent long-form YouTube edit (7-10, 10-20, or 20-40 min)."""
    with db_session() as conn:
        p_row = conn.execute("SELECT * FROM longform_projects WHERE id = ?", (project_id,)).fetchone()
        if not p_row:
            raise ValueError(f"Long-form project {project_id} not found")
        project = dict(p_row)
        v_row = conn.execute("SELECT * FROM videos WHERE id = ?", (project["video_id"],)).fetchone()
        video = dict(v_row)
        t_row = conn.execute("SELECT * FROM transcripts WHERE video_id = ?", (project["video_id"],)).fetchone()
        if t_row and t_row["engine_used"] == "audio-energy-fallback":
            raise ValueError("Placeholder transcript. Run analysis again with a speech model.")
        segments = json.loads(t_row["segments_json"]) if t_row else []
        hl_rows = conn.execute(
            "SELECT * FROM highlights WHERE video_id = ? ORDER BY ai_score DESC", (project["video_id"],)
        ).fetchall()
        highlights = [dict(r) for r in hl_rows]

    bracket = project["target_bracket"]
    t_min, t_max = BRACKET_RANGES.get(bracket, (600.0, 1200.0))
    raw_path = str(video.get("file_path") or "").strip()
    source_path = Path(raw_path) if raw_path else Path("")
    if not raw_path or not source_path.is_file():
        err_msg = f"Source video is currently '{video['status']}' and its local file is not ready yet. Wait for download & analysis to complete."
        with db_session() as conn:
            conn.execute(
                "UPDATE longform_projects SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (err_msg, utc_now_iso(), project_id),
            )
        raise FileNotFoundError(err_msg)

    try:
        return _run_longform_build(project_id, project, video, segments, highlights, source_path, t_min, t_max, bracket, progress_cb)
    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                "UPDATE longform_projects SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (str(exc), utc_now_iso(), project_id),
            )
        raise


def _run_longform_build(
    project_id: str,
    project: Dict[str, Any],
    video: Dict[str, Any],
    segments: List[Dict[str, Any]],
    highlights: List[Dict[str, Any]],
    source_path: Path,
    t_min: float,
    t_max: float,
    bracket: str,
    progress_cb: Callable[[float, str], None],
) -> Dict[str, Any]:
    src_info = probe_video(source_path)
    video_dur = src_info["duration_seconds"] or float(video.get("duration_seconds") or 0)
    has_audio = src_info.get("has_audio", True)

    dirs = settings.ensure_directories()
    cfg = json.loads(project.get("editing_config_json") or "{}")
    style_name = cfg.get("editing_style", "educational")
    style = EDITING_STYLES.get(style_name, EDITING_STYLES["educational"])
    sub_preset = cfg.get("subtitle_preset", "minimal_professional")
    include_subs = bool(cfg.get("include_subtitles", True))
    include_music = bool(cfg.get("include_music", True))
    quality = get_app_setting("video_quality", settings.default_video_quality)
    out_w, out_h = (1280, 720) if quality == "720p" else (1920, 1080)

    progress_cb(12.0, "Reconstructing coherent narrative & deduplicating sections...")
    sections = _select_narrative_sections(segments, highlights, video_dur, t_min, t_max)

    # Render automatic intro card (3s) + each narrative section + outro card (3s)
    part_files: List[Path] = []
    chapters: List[Dict[str, Any]] = []
    running_time = 0.0

    intro_frame = extract_best_frame(source_path, 0.0, min(video_dur, 30.0))
    intro_mp4 = dirs["longform"] / f"{project_id}_intro.mp4"
    _render_slate_card(
        intro_mp4,
        intro_frame,
        heading=video["title"],
        subheading="Curated Deep-Dive Production • ClipForge AI",
        duration=3.0,
        width=out_w,
        height=out_h,
    )
    part_files.append(intro_mp4)
    chapters.append({"timestamp": "00:00", "seconds": 0.0, "title": "Introduction"})
    running_time += 3.0

    remapped_segments: List[Dict[str, Any]] = []
    for idx, sec in enumerate(sections):
        pct = 20.0 + (idx / max(1, len(sections))) * 50.0
        progress_cb(pct, f"Editing chapter {idx + 1}/{len(sections)}: {sec['chapter_title'][:36]}...")

        s_t = float(sec["start_time"])
        e_t = float(sec["end_time"])
        sec_dur = max(1.0, e_t - s_t)
        part_mp4 = dirs["longform"] / f"{project_id}_part_{idx}.mp4"

        vf = (
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,"
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:black,"
            f"{style['eq']},fade=t=in:st=0:d=0.35,fade=t=out:st={max(0.4, sec_dur-0.35):.2f}:d=0.35"
        )
        args = ["-ss", f"{s_t:.3f}", "-i", str(source_path), "-t", f"{sec_dur:.3f}"]
        if has_audio:
            args.extend(
                [
                    "-vf",
                    vf,
                    "-af",
                    "highpass=f=80,afftdn=nf=-24,loudnorm=I=-14:TP=-1.5:LRA=11",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                ]
            )
        else:
            args.extend(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-vf",
                    vf,
                    "-shortest",
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                ]
            )

        args.extend(["-r", "24", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(part_mp4)])
        run_ffmpeg(args)
        part_files.append(part_mp4)

        chapters.append(
            {
                "timestamp": _fmt_chapter_ts(running_time),
                "seconds": round(running_time, 1),
                "title": sec["chapter_title"],
            }
        )

        # Remap transcript segments into longform timeline for subtitles
        for ts_seg in segments:
            if ts_seg["end"] >= s_t and ts_seg["start"] <= e_t:
                ns = running_time + max(0.0, ts_seg["start"] - s_t)
                ne = running_time + min(sec_dur, ts_seg["end"] - s_t)
                words = []
                for w in ts_seg.get("words") or []:
                    if w["end"] >= s_t and w["start"] <= e_t:
                        words.append(
                            {
                                "word": w["word"],
                                "start": round(running_time + max(0.0, w["start"] - s_t), 3),
                                "end": round(running_time + min(sec_dur, w["end"] - s_t), 3),
                            }
                        )
                remapped_segments.append(
                    {"start": round(ns, 3), "end": round(max(ns + 0.2, ne), 3), "text": ts_seg["text"], "words": words}
                )

        running_time += sec_dur

    outro_mp4 = dirs["longform"] / f"{project_id}_outro.mp4"
    _render_slate_card(
        outro_mp4,
        intro_frame,
        heading="Thanks for Watching",
        subheading="Subscribe & comment your favorite takeaway below",
        duration=3.0,
        width=out_w,
        height=out_h,
    )
    part_files.append(outro_mp4)
    chapters.append({"timestamp": _fmt_chapter_ts(running_time), "seconds": round(running_time, 1), "title": "Outro"})
    running_time += 3.0

    # Concat all parts cleanly
    progress_cb(76.0, "Assembling timeline, mixing audio bed & generating subtitles...")
    concat_txt = dirs["longform"] / f"{project_id}_concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in part_files), encoding="utf-8")

    assembled_mp4 = dirs["longform"] / f"{project_id}_assembled.mp4"
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(assembled_mp4)])

    # Generate subtitles & optionally burn + mix subtle background music
    sub_res = generate_subtitles(
        clip_id=project_id,
        segments=remapped_segments,
        clip_start=0.0,
        clip_end=running_time,
        preset_name=sub_preset,
        play_res=(out_w, out_h),
    )

    final_mp4 = dirs["longform"] / f"{project_id}_final.mp4"
    bgm_path = _pick_bgm_file(running_time) if include_music else None
    v_filter = f"ass='{escape_ffmpeg_filter_path(sub_res['ass_path'])}'" if include_subs else "null"

    if bgm_path and bgm_path.exists():
        run_ffmpeg(
            [
                "-i",
                str(assembled_mp4),
                "-stream_loop",
                "-1",
                "-i",
                str(bgm_path),
                "-filter_complex",
                f"[0:v]{v_filter}[vout];[1:a]atrim=0:{running_time:.2f},volume={style['music_volume']}[bgm];[0:a][bgm]amix=inputs=2:duration=first[aout]",
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(final_mp4),
            ]
        )
    elif include_subs:
        run_ffmpeg(
            [
                "-i",
                str(assembled_mp4),
                "-vf",
                v_filter,
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "20",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
                str(final_mp4),
            ]
        )
    else:
        shutil.copy2(assembled_mp4, final_mp4)

    # Clean intermediate parts
    for p in part_files:
        p.unlink(missing_ok=True)
    concat_txt.unlink(missing_ok=True)
    assembled_mp4.unlink(missing_ok=True)

    progress_cb(90.0, "Generating 16:9 thumbnail, SEO metadata, chapters & pinned comment...")
    actual_dur = probe_video(final_mp4)["duration_seconds"] or running_time
    duration_note = ""
    if actual_dur < t_min:
        duration_note = (
            f"Source video yielded {actual_dur/60:.1f} min of coherent non-repetitive content "
            f"(kept authentic rather than artificially padding to {bracket} min)."
        )

    chapters_text = "\n".join(f"{c['timestamp']} - {c['title']}" for c in chapters)
    title_base = video["title"]
    titles = [
        f"{title_base} — Complete Breakdown",
        f"Inside {title_base}: Key Takeaways & Deep Analysis",
        f"{title_base} (Curated {int(actual_dur // 60)}-Min Edition)",
    ]
    keywords = list(dict.fromkeys([w.lower() for w in re.findall(r"[A-Za-z]{4,}", title_base)][:8] + ["deep dive", "youtube", "analysis"]))
    hashtags = [f"#{re.sub(r'[^a-zA-Z0-9]', '', k)}" for k in keywords[:5]]

    if llm_client.is_external_configured():
        llm_res = llm_client.complete_json(
            system_prompt=(
                "Create accurate YouTube long-form metadata based strictly on the chapters & title. "
                "Return JSON: title_alternatives (3 strings), description (string), seo_keywords (array), "
                "hashtags (array), pinned_comment (string)."
            ),
            user_prompt=f"Title: {title_base}\nChapters:\n{chapters_text}",
        )
        if isinstance(llm_res, dict) and isinstance(llm_res.get("title_alternatives"), list):
            titles = llm_res["title_alternatives"][:3]
            keywords = llm_res.get("seo_keywords", keywords)
            hashtags = llm_res.get("hashtags", hashtags)
            pinned = llm_res.get("pinned_comment", "")
            desc = llm_res.get("description", "")
        else:
            pinned = ""
            desc = ""
    else:
        pinned = f"Which chapter stood out most to you? Jump to {chapters[1]['timestamp'] if len(chapters) > 1 else '00:00'} and share your thoughts below!"
        desc = (
            f"{titles[0]}\n\n"
            f"{duration_note + chr(10) + chr(10) if duration_note else ''}"
            f"Chapters:\n{chapters_text}\n\n"
            f"{' '.join(hashtags)}"
        )

    if not desc:
        desc = f"{titles[0]}\n\nChapters:\n{chapters_text}\n\n{' '.join(hashtags)}"
    if not pinned:
        pinned = f"What was your biggest takeaway? Check out {chapters[1]['timestamp'] if len(chapters) > 1 else '00:00'}!"

    thumb_path = generate_thumbnail(
        item_id=project_id,
        video_path=source_path,
        start_time=0.0,
        end_time=min(video_dur, 60.0),
        cover_text=titles[0][:42],
        category=style_name,
        aspect="16:9",
    )

    export_path = dirs["exports"] / f"{project_id}_longform.mp4"
    shutil.copy2(final_mp4, export_path)

    with db_session() as conn:
        conn.execute(
            """
            UPDATE longform_projects
            SET actual_duration = ?, title = ?, title_alternatives_json = ?, description = ?,
                seo_keywords_json = ?, hashtags_json = ?, chapters_json = ?, pinned_comment = ?,
                selected_sections_json = ?, output_path = ?, thumbnail_path = ?, subtitle_path = ?,
                export_path = ?, status = 'ready', error_message = NULL, updated_at = ?
            WHERE id = ?
            """,
            (
                round(actual_dur, 2),
                titles[0],
                json.dumps(titles),
                desc,
                json.dumps(keywords),
                json.dumps(hashtags),
                json.dumps(chapters),
                pinned,
                json.dumps(sections),
                str(final_mp4),
                str(thumb_path),
                sub_res["srt_path"],
                str(export_path),
                utc_now_iso(),
                project_id,
            ),
        )

    progress_cb(100.0, "Long-form YouTube video ready")
    log_activity("info", "longform", f"Rendered long-form project '{titles[0]}' ({actual_dur:.1f}s)")
    return {"project_id": project_id, "actual_duration": actual_dur}
