"""Short-form AI Clipping Engine: Story-driven 3 distinct Shorts (20-120s) with shot plans & quality review."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.config import settings
from backend.database import db_session, get_app_setting, log_activity, utc_now_iso
from backend.services.editing_engine import render_short_clip
from backend.services.thumbnail_metadata import generate_clip_metadata, generate_thumbnail

CLIP_PURPOSES = [
    "hook_opener",
    "storytelling_insight",
    "high_energy_takeaway",
]


def _pick_distinct_highlights(
    highlights: List[Dict[str, Any]],
    count: int,
    min_dur: int,
    max_dur: int,
) -> List[Dict[str, Any]]:
    """Select `count` non-overlapping, category-diverse story highlights enforcing 20-120s policy."""
    min_target = max(20.0, float(min_dur))
    max_target = min(120.0, max(75.0, float(max_dur)))

    # Filter out hard-rejected candidates first
    eligible = [
        h for h in highlights
        if not int(h.get("hard_rejected") or 0) and 20.0 <= float(h["duration"]) <= 120.0
    ]
    if not eligible:
        return []

    pool = sorted(eligible, key=lambda h: float(h["ai_score"]), reverse=True)
    selected: List[Dict[str, Any]] = []
    used_categories: set[str] = set()

    def overlaps(cand: Dict[str, Any]) -> bool:
        for s in selected:
            if not (cand["end_time"] <= s["start_time"] - 3.0 or cand["start_time"] >= s["end_time"] + 3.0):
                return True
        return False

    # Pass 1: maximize story & category diversity inside preferred duration
    for h in pool:
        if len(selected) >= count:
            break
        dur = float(h["duration"])
        if dur < min_target or dur > max_target:
            continue
        if overlaps(h):
            continue
        if h["category"] not in used_categories or len(pool) <= count:
            selected.append(h)
            used_categories.add(h["category"])

    # Pass 2: fill remaining slots without overlap within 20-120s
    if len(selected) < count:
        for h in pool:
            if len(selected) >= count:
                break
            if any(s["id"] == h["id"] for s in selected) or overlaps(h):
                continue
            selected.append(h)

    return selected[:count]


def generate_shorts_cycle_job(
    job_id: str,
    video_id: str,
    payload: Dict[str, Any],
    progress_cb: Callable[[float, str], None],
) -> Dict[str, Any]:
    """Generate the daily cycle of Shorts (default 3 distinct stories) for an analyzed video."""
    with db_session() as conn:
        v_row = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not v_row:
            raise ValueError(f"Video {video_id} not found")
        video = dict(v_row)

        t_row = conn.execute("SELECT * FROM transcripts WHERE video_id = ?", (video_id,)).fetchone()
        if t_row and t_row["engine_used"] == "audio-energy-fallback":
            raise ValueError("Placeholder transcript. Run analysis again with a speech model.")
        segments = json.loads(t_row["segments_json"]) if t_row else []

        hl_rows = conn.execute("SELECT * FROM highlights WHERE video_id = ? ORDER BY ai_score DESC", (video_id,)).fetchall()
        highlights = [dict(r) for r in hl_rows]

    if not highlights:
        raise ValueError("No highlights found for this video. Run AI Video Analysis first.")

    count = int(payload.get("count") or get_app_setting("daily_shorts_target", 3))
    min_dur = max(20, int(payload.get("min_duration") or get_app_setting("preferred_min_duration", 25)))
    max_dur = min(120, int(payload.get("max_duration") or get_app_setting("extended_max_duration", 120)))
    default_style = payload.get("editing_style") or get_app_setting("default_editing_style", "podcast")
    default_preset = payload.get("subtitle_preset") or get_app_setting("default_subtitle_preset", "viral_podcast")
    language = payload.get("language") or get_app_setting("default_language", "en")
    quality = get_app_setting("video_quality", settings.default_video_quality)
    domain = video.get("content_domain") or "general"

    chosen = _pick_distinct_highlights(highlights, count, min_dur, max_dur)
    if not chosen:
        msg = (
            "No candidate segments passed the 20-120s story completeness & context rules. "
            "No low-context Short was generated."
        )
        progress_cb(100.0, msg)
        log_activity("warning", "shorts", msg, {"video_id": video_id})
        return {"cycle_id": None, "clip_ids": [], "message": msg}

    cycle_id = f"cyc_{uuid.uuid4().hex[:8]}"
    raw_path = str(video.get("file_path") or "").strip()
    source_path = Path(raw_path) if raw_path else Path("")
    if not raw_path or not source_path.is_file():
        raise FileNotFoundError(
            f"Source video file is not ready or missing ({video['status']}). Wait for download/upload to finish."
        )
    dirs = settings.ensure_directories()

    alt_presets = ["viral_podcast", "high_energy_entertainment", "minimal_professional", "gaming", "cinematic"]
    created_ids: List[str] = []

    for idx, hl in enumerate(chosen):
        base_pct = (idx / max(1, len(chosen))) * 90.0
        progress_cb(base_pct + 5.0, f"Planning & rendering Short {idx + 1}/{len(chosen)}: {hl['suggested_title'][:36]}...")

        clip_id = f"clip_{uuid.uuid4().hex[:12]}"
        purpose = CLIP_PURPOSES[idx % len(CLIP_PURPOSES)]
        clip_style = payload.get("editing_style") or hl.get("suggested_editing_style") or default_style
        if idx > 0 and not payload.get("subtitle_preset"):
            clip_preset = (
                alt_presets[(alt_presets.index(default_preset) + idx) % len(alt_presets)]
                if default_preset in alt_presets
                else alt_presets[idx % len(alt_presets)]
            )
        else:
            clip_preset = default_preset

        s_t = float(hl["start_time"])
        e_t = float(hl["end_time"])
        if e_t - s_t > 120.0:
            e_t = s_t + 118.0

        narrative_bd = json.loads(hl.get("narrative_breakdown_json") or "{}")
        criteria_scores = json.loads(hl.get("criteria_scores_json") or "{}")

        render_res = render_short_clip(
            clip_id=clip_id,
            source_video=source_path,
            start_time=s_t,
            end_time=e_t,
            segments=segments,
            editing_style=clip_style,
            subtitle_preset=clip_preset,
            domain=domain,
            narrative_breakdown=narrative_bd,
            quality=quality,
            progress_cb=lambda p, m, b=base_pct, n=len(chosen): progress_cb(b + (p / n) * 0.85, m),
        )

        meta = generate_clip_metadata(
            title_seed=hl["suggested_title"],
            transcript=hl["transcript"],
            category=hl["category"],
            editing_style=clip_style,
            language=language,
        )
        title = meta["title_alternatives"][0] if meta.get("title_alternatives") else hl["suggested_title"]

        thumb_path = generate_thumbnail(
            item_id=clip_id,
            video_path=source_path,
            start_time=s_t,
            end_time=e_t,
            cover_text=meta.get("cover_text") or title,
            category=hl["category"],
            aspect="9:16",
        )

        export_path = dirs["exports"] / f"{clip_id}_export.mp4"
        shutil.copy2(render_res["edited_clip_path"], export_path)

        now = utc_now_iso()
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO clips (
                    id, video_id, highlight_id, cycle_id, clip_index, purpose,
                    title, title_alternatives_json, caption, description, hashtags_json,
                    keywords_json, cover_text, platform_metadata_json, start_time, end_time,
                    duration, editing_style, subtitle_preset, subtitle_config_json, language,
                    raw_clip_path, edited_clip_path, subtitle_ass_path, subtitle_srt_path,
                    thumbnail_path, export_path, shot_plan_json, quality_report_json,
                    editing_rationale, narrative_breakdown_json, criteria_scores_json,
                    subtitle_cues_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?)
                """,
                (
                    clip_id,
                    video_id,
                    hl["id"],
                    cycle_id,
                    idx + 1,
                    purpose,
                    title,
                    json.dumps(meta.get("title_alternatives", [title])),
                    meta.get("caption", ""),
                    meta.get("description", ""),
                    json.dumps(meta.get("hashtags", [])),
                    json.dumps(meta.get("keywords", [])),
                    meta.get("cover_text", ""),
                    json.dumps(meta.get("platform_metadata", {})),
                    s_t,
                    e_t,
                    render_res["duration"],
                    clip_style,
                    clip_preset,
                    json.dumps({}),
                    language,
                    render_res["raw_clip_path"],
                    render_res["edited_clip_path"],
                    render_res["subtitle_ass_path"],
                    render_res["subtitle_srt_path"],
                    str(thumb_path),
                    str(export_path),
                    json.dumps(render_res.get("shot_plan", []), ensure_ascii=False),
                    json.dumps(render_res.get("quality_report", {})),
                    render_res.get("editing_rationale", ""),
                    json.dumps(narrative_bd, ensure_ascii=False),
                    json.dumps(criteria_scores),
                    json.dumps(render_res.get("subtitle_cues", []), ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.execute("UPDATE highlights SET selected_for_cycle = 1 WHERE id = ?", (hl["id"],))
        created_ids.append(clip_id)

    progress_cb(100.0, f"Generated {len(created_ids)} story-complete Shorts ready for review")
    log_activity(
        "info",
        "shorts",
        f"Generated {len(created_ids)} Shorts for '{video['title']}' (cycle {cycle_id})",
        {"video_id": video_id, "clip_ids": created_ids},
    )
    return {"cycle_id": cycle_id, "clip_ids": created_ids}


def regenerate_single_clip_job(
    job_id: str,
    clip_id: str,
    payload: Dict[str, Any],
    progress_cb: Callable[[float, str], None],
) -> Dict[str, Any]:
    """Re-edit, trim, restyle, or apply edited subtitle cues/styling for an existing Short."""
    with db_session() as conn:
        c_row = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
        if not c_row:
            raise ValueError(f"Clip {clip_id} not found")
        clip = dict(c_row)
        v_row = conn.execute("SELECT * FROM videos WHERE id = ?", (clip["video_id"],)).fetchone()
        video = dict(v_row)
        t_row = conn.execute("SELECT * FROM transcripts WHERE video_id = ?", (clip["video_id"],)).fetchone()
        if t_row and t_row["engine_used"] == "audio-energy-fallback":
            raise ValueError("Placeholder transcript. Run analysis again with a speech model.")
        segments = json.loads(t_row["segments_json"]) if t_row else []

    s_t = float(payload.get("start_time") if payload.get("start_time") is not None else clip["start_time"])
    e_t = float(payload.get("end_time") if payload.get("end_time") is not None else clip["end_time"])
    if e_t - s_t < 20.0:
        e_t = s_t + 20.0
    if e_t - s_t > 120.0:
        e_t = s_t + 120.0

    style = payload.get("editing_style") or clip["editing_style"]
    preset = payload.get("subtitle_preset") or clip["subtitle_preset"]
    sub_cfg = payload.get("subtitle_config") if payload.get("subtitle_config") is not None else json.loads(clip.get("subtitle_config_json") or "{}")
    custom_cues = payload.get("subtitle_cues")
    if custom_cues is None and payload.get("start_time") is None and payload.get("end_time") is None:
        stored_cues = json.loads(clip.get("subtitle_cues_json") or "[]")
        if stored_cues:
            custom_cues = stored_cues

    quality = get_app_setting("video_quality", settings.default_video_quality)
    raw_path = str(video.get("file_path") or "").strip()
    source_path = Path(raw_path) if raw_path else Path("")
    if not raw_path or not source_path.is_file():
        raise FileNotFoundError(
            f"Source video file is not ready or missing ({video['status']}). Wait for download/upload to finish."
        )
    dirs = settings.ensure_directories()
    narrative_bd = json.loads(clip.get("narrative_breakdown_json") or "{}")

    render_res = render_short_clip(
        clip_id=clip_id,
        source_video=source_path,
        start_time=s_t,
        end_time=e_t,
        segments=segments,
        editing_style=style,
        subtitle_preset=preset,
        subtitle_config=sub_cfg,
        custom_cues=custom_cues,
        domain=video.get("content_domain") or "general",
        narrative_breakdown=narrative_bd,
        quality=quality,
        progress_cb=progress_cb,
    )

    thumb_path = generate_thumbnail(
        item_id=clip_id,
        video_path=source_path,
        start_time=s_t,
        end_time=e_t,
        cover_text=clip.get("cover_text") or clip["title"],
        category=style,
        aspect="9:16",
    )

    export_path = dirs["exports"] / f"{clip_id}_export.mp4"
    shutil.copy2(render_res["edited_clip_path"], export_path)

    with db_session() as conn:
        conn.execute(
            """
            UPDATE clips
            SET start_time = ?, end_time = ?, duration = ?, editing_style = ?, subtitle_preset = ?,
                subtitle_config_json = ?, raw_clip_path = ?, edited_clip_path = ?,
                subtitle_ass_path = ?, subtitle_srt_path = ?, thumbnail_path = ?, export_path = ?,
                shot_plan_json = ?, quality_report_json = ?, editing_rationale = ?,
                subtitle_cues_json = ?, status = 'ready', error_message = NULL, updated_at = ?
            WHERE id = ?
            """,
            (
                s_t,
                e_t,
                render_res["duration"],
                style,
                preset,
                json.dumps(sub_cfg),
                render_res["raw_clip_path"],
                render_res["edited_clip_path"],
                render_res["subtitle_ass_path"],
                render_res["subtitle_srt_path"],
                str(thumb_path),
                str(export_path),
                json.dumps(render_res.get("shot_plan", []), ensure_ascii=False),
                json.dumps(render_res.get("quality_report", {})),
                render_res.get("editing_rationale", ""),
                json.dumps(render_res.get("subtitle_cues", []), ensure_ascii=False),
                utc_now_iso(),
                clip_id,
            ),
        )
    return {"clip_id": clip_id, "status": "ready"}
