"""Shot Planning & Contextual Validation Engine (Speaker-First & Action-Aware)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.utils.vision_helper import analyze_frame_semantics

CHESS_VISUAL_CUES = (
    "move", "checkmate", "mate", "blunder", "sacrifice", "fork", "pin",
    "pawn", "knight", "bishop", "rook", "queen", "king", "board", "position",
    "square", "castl", "gambit", "e4", "d4", "nf3", "qh5", "takes", "capture",
)

DEMO_VISUAL_CUES = (
    "look at", "here", "screen", "code", "step", "click", "diagram", "chart",
    "notice", "shows", "button", "menu", "play", "gameplay", "pan", "cook",
    "example", "see how", "demonstrate", "result",
)

REACTION_CUES = ("wow", "what", "insane", "wait", "no way", "oh", "haha", "crazy", "resign", "really", "actually")


def _sample_clip_semantics(
    source_video: Path,
    start_time: float,
    end_time: float,
) -> List[Dict[str, Any]]:
    """Sample frames evenly across [start_time, end_time] to locate faces & boards/screens."""
    cap = cv2.VideoCapture(str(source_video))
    if not cap.isOpened():
        return []

    span = max(1.0, end_time - start_time)
    n_samples = min(28, max(6, int(span / 2.2)))
    samples: List[Dict[str, Any]] = []

    for i in range(n_samples):
        t = start_time + (i + 0.5) * (span / n_samples)
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        h, w = frame.shape[:2]
        small_w = 480
        small = cv2.resize(frame, (small_w, max(1, int(h * (small_w / max(1, w))))))
        sem = analyze_frame_semantics(small)
        sem["time"] = round(t, 2)
        samples.append(sem)

    cap.release()
    return samples


def _nearest_sample(samples: List[Dict[str, Any]], target_t: float) -> Optional[Dict[str, Any]]:
    if not samples:
        return None
    return min(samples, key=lambda s: abs(s["time"] - target_t))


def _box_center_to_crop(box: List[float], margin_scale: float = 1.6) -> List[float]:
    """Convert normalized object/face box [x, y, w, h] into [cx, cy, zoom_w, zoom_h] crop guidance."""
    x, y, w, h = box
    cx = max(0.12, min(0.88, x + w / 2.0))
    cy = max(0.12, min(0.88, y + h / 2.0))
    return [round(cx, 3), round(cy, 3), round(min(1.0, w * margin_scale), 3), round(min(1.0, h * margin_scale), 3)]


def build_shot_plan(
    source_video: Path,
    start_time: float,
    end_time: float,
    segments: List[Dict[str, Any]],
    domain: str = "general",
    editing_style: str = "podcast",
    narrative_breakdown: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate and validate a speaker-first, action-aware shot plan before rendering."""
    clip_dur = max(1.0, end_time - start_time)
    samples = _sample_clip_semantics(source_video, start_time, end_time)

    # Collect segments overlapping [start_time, end_time]
    clip_segs = [
        s for s in segments if float(s["end"]) > start_time and float(s["start"]) < end_time
    ]
    if not clip_segs:
        clip_segs = [
            {
                "start": start_time,
                "end": end_time,
                "text": (narrative_breakdown or {}).get("hook", "Visual segment"),
                "speaker": "Speaker 1",
            }
        ]

    # Map distinct speakers -> horizontal face slot (left=0, right=1 or center=0)
    speakers_order: List[str] = []
    for s in clip_segs:
        spk = s.get("speaker", "Speaker 1")
        if spk not in speakers_order:
            speakers_order.append(spk)

    # Gather representative faces & object boxes across the clip
    all_faces = [f for sm in samples for f in sm.get("face_boxes", [])]
    all_objects = [o for sm in samples for o in sm.get("object_boxes", [])]

    raw_shots: List[Dict[str, Any]] = []
    n_segs = len(clip_segs)
    board_shot_time = 0.0
    speaker_shot_time = 0.0

    for idx, seg in enumerate(clip_segs):
        s_t = max(start_time, float(seg["start"]))
        e_t = min(end_time, float(seg["end"]))
        if idx == 0:
            s_t = start_time
        if idx == n_segs - 1:
            e_t = end_time
        if e_t <= s_t:
            continue

        rel_s = round(s_t - start_time, 3)
        rel_e = round(e_t - start_time, 3)
        mid_t = (s_t + e_t) / 2.0
        text = seg.get("text", "").strip()
        low = text.lower()
        spk = seg.get("speaker", "Speaker 1")

        # Determine narrative purpose by timeline position
        frac = idx / max(1, n_segs - 1) if n_segs > 1 else 0.0
        if idx == 0 or frac < 0.16:
            purpose = "hook"
        elif frac < 0.35:
            purpose = "context"
        elif frac < 0.72:
            purpose = "development"
        elif frac < 0.88:
            purpose = "climax"
        else:
            purpose = "payoff"

        sm = _nearest_sample(samples, mid_t) or {}
        faces = sm.get("face_boxes", [])
        objects = sm.get("object_boxes", [])

        has_chessboard = any(o["label"] == "chessboard_or_game" for o in objects)
        has_screen = any(o["label"] == "screen_or_diagram" for o in objects)
        chess_cue = any(cue in low for cue in CHESS_VISUAL_CUES)
        demo_cue = any(cue in low for cue in DEMO_VISUAL_CUES)
        reaction_cue = any(cue in low for cue in REACTION_CUES)

        # Speaker-First & Context Hierarchy Decision
        selected_visual = "active_speaker"
        crop_mode = "wide_letterbox"
        crop_box = [0.5, 0.5, 1.0, 1.0]
        is_cutaway = False
        is_stacked = False
        reason = f"Speaker-first: keep focus on {spk} while explaining."

        # Rule A: Relevant Chessboard / Tutorial Screen cutaway ONLY during development/climax when object exists
        # Never show board/screen at hook or final payoff if speaker faces exist, and cap cutaway share <= 55%
        seg_len = rel_e - rel_s
        allow_cutaway = (
            purpose in ("development", "climax", "context")
            and 0 < idx < (n_segs - 1)
            and ((board_shot_time + seg_len) / clip_dur) <= 0.55
        )

        if allow_cutaway and (has_chessboard and (domain == "chess" or chess_cue)):
            board_obj = next(o for o in objects if o["label"] == "chessboard_or_game")
            selected_visual = "chessboard"
            crop_mode = "board_or_screen"
            crop_box = board_obj["box"]
            is_cutaway = True
            board_shot_time += (rel_e - rel_s)
            reason = f"Chess context cutaway: show board position as {spk} discusses move/outcome."
        elif allow_cutaway and (has_screen and (domain in ("tutorial", "education", "gaming", "cooking") or demo_cue)):
            scr_obj = next(o for o in objects if o["label"] == "screen_or_diagram")
            selected_visual = "screen_demo"
            crop_mode = "board_or_screen"
            crop_box = scr_obj["box"]
            is_cutaway = True
            board_shot_time += (rel_e - rel_s)
            reason = f"Action/demonstration cutaway: show screen/diagram while {spk} demonstrates step."
        elif faces:
            # Speaker-first framing; choose left vs right face if 2+ speakers visible
            spk_idx = speakers_order.index(spk) if spk in speakers_order else 0
            if len(faces) >= 2:
                face_box = faces[spk_idx % len(faces)]
                # Check if this is a short reaction right after a prior speaker's climax/move
                if purpose in ("climax", "payoff") and idx > 0 and spk != clip_segs[idx - 1].get("speaker") and reaction_cue:
                    selected_visual = "listener_reaction"
                    crop_mode = "secondary_face"
                    reason = f"Reaction shot: capture {spk}'s response after key development."
                else:
                    selected_visual = "active_speaker"
                    crop_mode = "speaker_face"
                    reason = f"Speaker-first: frame active speaker ({spk}) in multi-participant shot."
            else:
                face_box = faces[0]
                selected_visual = "active_speaker"
                crop_mode = "speaker_face"
                reason = f"Speaker-first: keep {spk} centered during {purpose}."
            crop_box = _box_center_to_crop(face_box)
            # Detect vertically stacked webcams (e.g. player top-right, opponent bottom-right)
            is_stacked = False
            if len(faces) >= 2:
                fcx = face_box[0] + face_box[2] / 2.0
                fcy = face_box[1] + face_box[3] / 2.0
                for other in faces:
                    if other is face_box:
                        continue
                    ocx = other[0] + other[2] / 2.0
                    ocy = other[1] + other[3] / 2.0
                    if abs(fcx - ocx) < 0.28 and abs(fcy - ocy) > 0.24:
                        is_stacked = True
                        break
            speaker_shot_time += (rel_e - rel_s)
        else:
            is_stacked = False
            # No close-up face detected -> prefer stable wide shot over invented zoom
            if objects:
                crop_mode = "board_or_screen"
                crop_box = objects[0]["box"]
                selected_visual = "screen_demo" if objects[0]["label"] == "screen_or_diagram" else "chessboard"
                reason = "Stable visual framing on detected screen/board subject (no close-up speaker face in frame)."
            else:
                selected_visual = "wide_shot"
                crop_mode = "wide_letterbox"
                crop_box = [0.5, 0.5, 1.0, 1.0]
                reason = "Stable wider shot preserving full scene context."

        raw_shots.append(
            {
                "shot_index": len(raw_shots) + 1,
                "source_start": round(s_t, 3),
                "source_end": round(e_t, 3),
                "clip_start": rel_s,
                "clip_end": rel_e,
                "duration": round(rel_e - rel_s, 3),
                "selected_visual": selected_visual,
                "speaker_id": spk,
                "transcript_segment": text,
                "reason": reason,
                "narrative_purpose": purpose,
                "crop_mode": crop_mode,
                "crop_box": crop_box,
                "is_stacked": is_stacked,
                "transition": "cut",
                "is_cutaway": is_cutaway,
            }
        )

    validation = validate_shot_plan(raw_shots, clip_dur, all_faces, all_objects)
    return {
        "shots": validation["shots"],
        "valid": validation["valid"],
        "issues": validation["issues"],
        "repaired": validation["repaired"],
        "face_boxes": all_faces[:6],
        "object_boxes": [o["box"] for o in all_objects[:4]],
        "summary": _summarize_shot_plan(validation["shots"], domain),
    }


def validate_shot_plan(
    shots: List[Dict[str, Any]],
    clip_duration: float,
    all_faces: List[List[float]],
    all_objects: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Validate logical continuity, minimum shot duration, reaction order, and merge tiny fragments."""
    issues: List[str] = []
    repaired = False

    if not shots:
        fallback = [
            {
                "shot_index": 1,
                "source_start": 0.0,
                "source_end": clip_duration,
                "clip_start": 0.0,
                "clip_end": round(clip_duration, 3),
                "duration": round(clip_duration, 3),
                "selected_visual": "wide_shot",
                "speaker_id": "Speaker 1",
                "transcript_segment": "",
                "reason": "Fallback stable wide shot",
                "narrative_purpose": "context",
                "crop_mode": "wide_letterbox",
                "crop_box": [0.5, 0.5, 1.0, 1.0],
                "transition": "cut",
                "is_cutaway": False,
            }
        ]
        return {"valid": True, "issues": ["Used fallback wide shot"], "repaired": True, "shots": fallback}

    # Repair 1: Ensure contiguous timestamps starting at 0.0 and ending at clip_duration
    cleaned: List[Dict[str, Any]] = []
    cursor = 0.0
    for sh in shots:
        s = dict(sh)
        if s["clip_start"] != cursor:
            shift = s["clip_start"] - cursor
            s["clip_start"] = round(cursor, 3)
            s["source_start"] = round(s["source_start"] - shift, 3)
        s["duration"] = round(max(0.1, s["clip_end"] - s["clip_start"]), 3)
        cursor = s["clip_end"]
        cleaned.append(s)

    if cleaned:
        diff = round(clip_duration - cleaned[-1]["clip_end"], 3)
        if abs(diff) > 0.01:
            cleaned[-1]["clip_end"] = round(clip_duration, 3)
            cleaned[-1]["source_end"] = round(cleaned[-1]["source_end"] + diff, 3)
            cleaned[-1]["duration"] = round(cleaned[-1]["clip_end"] - cleaned[-1]["clip_start"], 3)
            repaired = True

    # Repair 2: Merge chaotic micro-shots (< 2.4s) unless it's the only shot
    merged: List[Dict[str, Any]] = []
    for s in cleaned:
        if not merged:
            merged.append(s)
            continue
        prev = merged[-1]
        same_visual = (
            prev["selected_visual"] == s["selected_visual"]
            and prev["crop_mode"] == s["crop_mode"]
            and (prev["is_cutaway"] or prev["speaker_id"] == s["speaker_id"])
        )
        if s["duration"] < 2.4 or same_visual:
            prev["clip_end"] = s["clip_end"]
            prev["source_end"] = s["source_end"]
            prev["duration"] = round(prev["clip_end"] - prev["clip_start"], 3)
            if s["transcript_segment"]:
                prev["transcript_segment"] = f"{prev['transcript_segment']} {s['transcript_segment']}".strip()
            repaired = True
        else:
            merged.append(s)

    # If the very first shot is < 2.4s and a second shot exists, merge forward
    if len(merged) > 1 and merged[0]["duration"] < 2.4:
        nxt = merged[1]
        nxt["clip_start"] = merged[0]["clip_start"]
        nxt["source_start"] = merged[0]["source_start"]
        nxt["duration"] = round(nxt["clip_end"] - nxt["clip_start"], 3)
        nxt["transcript_segment"] = f"{merged[0]['transcript_segment']} {nxt['transcript_segment']}".strip()
        merged.pop(0)
        repaired = True

    # Rule 3: Never place a listener_reaction before any hook/context statement
    if merged and merged[0]["selected_visual"] == "listener_reaction":
        merged[0]["selected_visual"] = "active_speaker"
        merged[0]["crop_mode"] = "speaker_face" if all_faces else "wide_letterbox"
        issues.append("Reassigned opening reaction shot to active speaker for proper setup order.")
        repaired = True

    # Re-index cleanly & ensure every shot passes contextual assertions
    valid = True
    for i, s in enumerate(merged):
        s["shot_index"] = i + 1
        if s["duration"] <= 0 or not s.get("reason") or not s.get("narrative_purpose"):
            valid = False
            issues.append(f"Shot {i + 1} invalid duration or missing rationale.")

    return {"valid": valid, "issues": issues, "repaired": repaired, "shots": merged}


def _summarize_shot_plan(shots: List[Dict[str, Any]], domain: str) -> str:
    seq = " -> ".join(f"{s['selected_visual']}({s['duration']:.1f}s)" for s in shots)
    return f"Domain [{domain}] {len(shots)}-shot plan: {seq}"
