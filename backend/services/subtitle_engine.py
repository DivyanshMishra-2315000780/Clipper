"""Advanced Animated Word-by-Word Subtitle Engine (ASS + SRT) with 5+ Presets,
Face & Object Safe Placement, Uncertain-Segment Flagging, and Editable Cues.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.config import settings

# ASS color format is &HAABBGGRR (Alpha, Blue, Green, Red)
SUBTITLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "viral_podcast": {
        "label": "Viral Podcast",
        "font": "Nirmala UI",
        "font_size": 72,
        "primary_hex": "#FFFFFF",
        "highlight_hex": "#FFD60A",
        "outline_hex": "#000000",
        "outline_width": 5,
        "shadow": 3,
        "border_style": 1,
        "bold": -1,
        "words_per_line": 4,
        "emojis": False,
        "speaker_tags": True,
        "position": "lower",
        "animate_scale": True,
    },
    "gaming": {
        "label": "Gaming",
        "font": "Impact",
        "font_size": 76,
        "primary_hex": "#E2E8F0",
        "highlight_hex": "#00F5D4",
        "outline_hex": "#090D16",
        "outline_width": 6,
        "shadow": 4,
        "border_style": 1,
        "bold": -1,
        "words_per_line": 3,
        "emojis": True,
        "speaker_tags": False,
        "position": "lower",
        "animate_scale": True,
    },
    "cinematic": {
        "label": "Cinematic Storytelling",
        "font": "Georgia",
        "font_size": 56,
        "primary_hex": "#F8FAFC",
        "highlight_hex": "#F59E0B",
        "outline_hex": "#0F172A",
        "outline_width": 3,
        "shadow": 2,
        "border_style": 1,
        "bold": 0,
        "words_per_line": 5,
        "emojis": False,
        "speaker_tags": False,
        "position": "bottom",
        "animate_scale": False,
    },
    "minimal_professional": {
        "label": "Minimal Professional",
        "font": "Segoe UI",
        "font_size": 58,
        "primary_hex": "#F1F5F9",
        "highlight_hex": "#38BDF8",
        "outline_hex": "#0F172A",
        "outline_width": 3,
        "shadow": 0,
        "border_style": 3,
        "bold": -1,
        "words_per_line": 5,
        "emojis": False,
        "speaker_tags": True,
        "position": "lower",
        "animate_scale": False,
    },
    "high_energy_entertainment": {
        "label": "High-Energy Entertainment",
        "font": "Nirmala UI",
        "font_size": 78,
        "primary_hex": "#FFFFFF",
        "highlight_hex": "#FF4D6D",
        "outline_hex": "#000000",
        "outline_width": 6,
        "shadow": 3,
        "border_style": 1,
        "bold": -1,
        "words_per_line": 3,
        "emojis": True,
        "speaker_tags": True,
        "position": "lower",
        "animate_scale": True,
    },
}

EMOJI_HINTS = {
    "money": "💰", "million": "🚀", "billion": "🚀", "fire": "🔥", "crazy": "🤯",
    "secret": "🤫", "mistake": "⚠️", "truth": "💡", "love": "❤️", "laugh": "😂",
    "funny": "😂", "win": "🏆", "growth": "📈", "shock": "😱", "stop": "🛑",
    "focus": "🎯", "fast": "⚡", "idea": "💡", "king": "👑",
}

POWER_WORDS = {
    "never", "always", "secret", "truth", "biggest", "mistake", "million", "billion",
    "stop", "why", "how", "insane", "crazy", "critical", "exact", "free", "fast", "checkmate", "blunder",
}


def hex_to_ass_color(hex_color: str, alpha: str = "00") -> str:
    h = hex_color.strip().lstrip("#")
    if len(h) != 6:
        return f"&H{alpha}FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha}{b.upper()}{g.upper()}{r.upper()}"


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _format_srt_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _choose_safe_margin_v(
    face_boxes: List[List[float]],
    object_boxes: List[List[float]],
    position_pref: str,
    play_res_y: int,
) -> Tuple[int, int]:
    """Return (alignment, margin_v) with mobile safe margins avoiding faces AND boards/objects."""
    if position_pref == "top":
        return 8, int(play_res_y * 0.14)
    if position_pref == "bottom":
        base_margin = int(play_res_y * 0.11)
    elif position_pref == "center_low":
        base_margin = int(play_res_y * 0.22)
    else:
        base_margin = int(play_res_y * 0.15)

    obstacles = (face_boxes or []) + (object_boxes or [])
    if obstacles:
        # Check if lower-middle region is heavily occupied by objects/faces while top is clear
        lower_occupied = any((b[1] + b[3]) > 0.72 and b[1] < 0.88 for b in obstacles)
        top_occupied = any(b[1] < 0.22 for b in obstacles)
        if lower_occupied and not top_occupied:
            return 8, int(play_res_y * 0.12)
        if not lower_occupied:
            # Keep captions comfortably below lowest obstacle while respecting mobile bottom safe zone (>=8%)
            max_bottom = max(b[1] + b[3] for b in obstacles)
            safe_gap = int((1.0 - max_bottom - 0.04) * play_res_y)
            safe_margin = max(int(play_res_y * 0.09), min(int(play_res_y * 0.20), safe_gap))
            return 2, safe_margin

    return 2, base_margin


def _extract_words_for_range(
    segments: List[Dict[str, Any]],
    clip_start: float,
    clip_end: float,
    time_remap_fn: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    words_out: List[Dict[str, Any]] = []
    max_dur = max(0.5, clip_end - clip_start)
    for seg in segments:
        if seg["end"] < clip_start or seg["start"] > clip_end:
            continue
        speaker = seg.get("speaker", "Speaker 1")
        seg_uncertain = bool(seg.get("uncertain", False))
        seg_words = seg.get("words") or []
        if seg_words:
            for w in seg_words:
                ws = float(w["start"])
                we = float(w["end"])
                if we < clip_start or ws > clip_end:
                    continue
                rel_s = max(0.0, ws - clip_start)
                rel_e = max(rel_s + 0.06, min(max_dur, we - clip_start))
                if time_remap_fn:
                    mapped = time_remap_fn(rel_s, rel_e)
                    if mapped is None:
                        continue
                    rel_s, rel_e = mapped
                txt = (w.get("word") or "").strip()
                prob = float(w.get("prob", 0.9))
                if txt:
                    words_out.append(
                        {
                            "word": txt,
                            "start": round(rel_s, 3),
                            "end": round(rel_e, 3),
                            "speaker": speaker,
                            "uncertain": seg_uncertain or (prob < 0.58),
                        }
                    )
        else:
            tokens = [t for t in (seg.get("text") or "").split() if t]
            if not tokens:
                continue
            s0 = max(clip_start, float(seg["start"]))
            e0 = min(clip_end, float(seg["end"]))
            span = max(0.2, e0 - s0)
            step = span / len(tokens)
            for idx, tok in enumerate(tokens):
                rel_s = max(0.0, (s0 - clip_start) + idx * step)
                rel_e = min(max_dur, rel_s + step)
                if time_remap_fn:
                    mapped = time_remap_fn(rel_s, rel_e)
                    if mapped is None:
                        continue
                    rel_s, rel_e = mapped
                words_out.append(
                    {
                        "word": tok,
                        "start": round(rel_s, 3),
                        "end": round(max(rel_s + 0.06, rel_e), 3),
                        "speaker": speaker,
                        "uncertain": seg_uncertain,
                    }
                )
    return words_out


def generate_subtitles(
    clip_id: str,
    segments: List[Dict[str, Any]],
    clip_start: float,
    clip_end: float,
    preset_name: str = "viral_podcast",
    custom_config: Optional[Dict[str, Any]] = None,
    face_boxes: Optional[List[List[float]]] = None,
    object_boxes: Optional[List[List[float]]] = None,
    play_res: Tuple[int, int] = (1080, 1920),
    time_remap_fn: Optional[Any] = None,
    custom_cues: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Build synchronized word-by-word .ass, .srt, and editable cues list."""
    dirs = settings.ensure_directories()
    preset = dict(SUBTITLE_PRESETS.get(preset_name, SUBTITLE_PRESETS["viral_podcast"]))
    if custom_config:
        preset.update({k: v for k, v in custom_config.items() if v is not None})

    play_x, play_y = play_res
    align, margin_v = _choose_safe_margin_v(
        face_boxes or [], object_boxes or [], preset.get("position", "lower"), play_y
    )

    font_size = int(preset["font_size"])
    if play_x > play_y:
        font_size = int(font_size * 0.72)

    primary_ass = hex_to_ass_color(preset["primary_hex"])
    highlight_ass = hex_to_ass_color(preset["highlight_hex"])
    outline_ass = hex_to_ass_color(preset["outline_hex"])
    back_ass = "&H80000000" if preset["border_style"] == 3 else "&H64000000"

    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_x}
PlayResY: {play_y}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{preset['font']},{font_size},{primary_ass},{highlight_ass},{outline_ass},{back_ass},{preset['bold']},0,0,0,100,100,0,0,{preset['border_style']},{preset['outline_width']},{preset['shadow']},{align},70,70,{margin_v},1
Style: Speaker,{preset['font']},{max(26, int(font_size * 0.42))},{highlight_ass},{primary_ass},{outline_ass},&H80000000,-1,0,0,0,100,100,0,0,1,3,1,{align},70,70,{margin_v + font_size + 18},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    cues_out: List[Dict[str, Any]] = []
    chunks: List[List[Dict[str, Any]]] = []

    if custom_cues:
        # Rebuild timed word chunks from user-edited cues (preserving manual text & timestamp edits)
        for idx, cue in enumerate(custom_cues):
            cs = max(0.0, float(cue.get("start", 0.0)))
            ce = max(cs + 0.2, float(cue.get("end", cs + 1.0)))
            text = (cue.get("text") or "").strip()
            if not text:
                continue
            tokens = text.split()
            step = (ce - cs) / max(1, len(tokens))
            spk = cue.get("speaker", "Speaker 1")
            chunk_words = []
            for wi, tok in enumerate(tokens):
                ws = round(cs + wi * step, 3)
                we = round(min(ce, ws + step), 3)
                chunk_words.append({"word": tok, "start": ws, "end": we, "speaker": spk, "uncertain": False})
            chunks.append(chunk_words)
        total_words = sum(len(ch) for ch in chunks)
    else:
        words = _extract_words_for_range(segments, clip_start, clip_end, time_remap_fn=time_remap_fn)
        total_words = len(words)
        wpl = max(2, int(preset.get("words_per_line", 4)))
        cur_chunk: List[Dict[str, Any]] = []
        for w in words:
            # Break cue if speaker switched or pause > 0.65s between words so captions never linger across silence
            if cur_chunk and (w["speaker"] != cur_chunk[-1]["speaker"] or (w["start"] - cur_chunk[-1]["end"]) > 0.65):
                chunks.append(cur_chunk)
                cur_chunk = []
            cur_chunk.append(w)
            ends_punc = w["word"].endswith((".", "!", "?", ","))
            if len(cur_chunk) >= wpl or (ends_punc and len(cur_chunk) >= 2):
                chunks.append(cur_chunk)
                cur_chunk = []
        if cur_chunk:
            chunks.append(cur_chunk)

    ass_lines: List[str] = []
    srt_lines: List[str] = []
    prev_speaker: Optional[str] = None

    for c_idx, chunk in enumerate(chunks):
        c_start = round(chunk[0]["start"], 3)
        c_end = round(max(c_start + 0.12, chunk[-1]["end"]), 3)
        line_text = " ".join(w["word"] for w in chunk)
        speaker = chunk[0].get("speaker", "Speaker 1")
        uncertain = any(bool(w.get("uncertain")) for w in chunk)

        cues_out.append(
            {
                "id": c_idx + 1,
                "start": c_start,
                "end": c_end,
                "text": line_text,
                "speaker": speaker,
                "uncertain": uncertain,
            }
        )

        srt_lines.append(f"{c_idx + 1}\n{_format_srt_time(c_start)} --> {_format_srt_time(c_end)}\n{line_text}\n")

        if preset.get("speaker_tags") and speaker != prev_speaker and len(chunks) > 2:
            prev_speaker = speaker
            ass_lines.append(
                f"Dialogue: 1,{_format_ass_time(c_start)},{_format_ass_time(c_end)},Speaker,,0,0,0,,{speaker.upper()}"
            )

        emoji_suffix = ""
        if preset.get("emojis"):
            for w in chunk:
                clean = re.sub(r"[^\w]", "", w["word"].lower())
                if clean in EMOJI_HINTS:
                    emoji_suffix = f" {EMOJI_HINTS[clean]}"
                    break

        for active_i, active_w in enumerate(chunk):
            ev_s = active_w["start"]
            # Clamp strictly to chunk end so captions never persist after speech finishes
            ev_e = min(c_end, chunk[active_i + 1]["start"] if active_i + 1 < len(chunk) else active_w["end"])
            ev_e = max(ev_s + 0.05, ev_e)

            rendered_parts = []
            for j, w in enumerate(chunk):
                clean = re.sub(r"[^\w]", "", w["word"].lower())
                is_power = clean in POWER_WORDS or bool(re.search(r"\d", w["word"]))
                safe_word = w["word"].replace("{", "(").replace("}", ")")
                if j == active_i:
                    if preset.get("animate_scale"):
                        rendered_parts.append(
                            f"{{\\c{highlight_ass}\\fscx112\\fscy112\\t(0,100,\\fscx100\\fscy100)}}{safe_word}{{\\r}}"
                        )
                    else:
                        rendered_parts.append(f"{{\\c{highlight_ass}}}{safe_word}{{\\r}}")
                elif is_power:
                    rendered_parts.append(f"{{\\c{highlight_ass}}}{safe_word}{{\\r}}")
                else:
                    rendered_parts.append(safe_word)

            rendered_line = " ".join(rendered_parts) + emoji_suffix
            ass_lines.append(
                f"Dialogue: 0,{_format_ass_time(ev_s)},{_format_ass_time(ev_e)},Default,,0,0,0,,{rendered_line}"
            )

    ass_path = dirs["subtitles"] / f"{clip_id}.ass"
    srt_path = dirs["subtitles"] / f"{clip_id}.srt"
    ass_path.write_text(ass_header + "\n".join(ass_lines) + "\n", encoding="utf-8")
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    return {
        "ass_path": str(ass_path),
        "srt_path": str(srt_path),
        "word_count": total_words,
        "cues": cues_out,
        "preset_used": preset_name,
    }
