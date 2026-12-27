"""AI Video Understanding Engine: chunked transcription, acoustic speaker diarization,
unified visual+speech timeline, story-driven candidate assembly, and 7-criterion scoring.
"""

from __future__ import annotations

import json
import math
import os
import re
import uuid
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.config import settings
from backend.database import db_session, get_app_setting, log_activity, utc_now_iso
from backend.utils.ffmpeg_helper import extract_audio_wav, probe_video
from backend.utils.llm_client import llm_client
from backend.utils.vision_helper import analyze_frame_semantics

HIGHLIGHT_CATEGORIES = [
    ("funny_moment", ["haha", "laugh", "funny", "joke", "hilarious", "comedy", "crazy", "lmao", "bro what"]),
    ("unexpected_moment", ["wait what", "unexpected", "plot twist", "suddenly", "no way", "shocked", "surprise", "blunder", "actually"]),
    ("strong_argument", ["disagree", "problem is", "truth is", "unpopular opinion", "wrong", "debate", "reason why", "prove"]),
    ("emotional_moment", ["cry", "tears", "heart", "grateful", "lost", "pain", "love", "proud", "honest", "vulnerable"]),
    ("educational_moment", ["how to", "step", "framework", "method", "explain", "tutorial", "principle", "understand", "works", "diagram"]),
    ("interesting_fact", ["percent", "study", "research", "million", "billion", "fact", "data", "history", "discovered"]),
    ("strong_hook", ["secret", "mistake", "stop doing", "nobody talks", "listen", "here's why", "the truth", "biggest", "watch this"]),
    ("surprising_reaction", ["oh my god", "insane", "unbelievable", "wild", "seriously", "reaction", "checkmate", "resign"]),
    ("memorable_statement", ["remember", "lesson", "never forget", "always", "quote", "mindset", "rule", "future"]),
    ("storytelling_highlight", ["story", "happened", "remember when", "first time", "years ago", "day i", "moment", "result"]),
]

STYLE_BY_CATEGORY = {
    "funny_moment": "entertainment",
    "unexpected_moment": "entertainment",
    "strong_argument": "commentary",
    "emotional_moment": "cinematic_storytelling",
    "educational_moment": "educational",
    "interesting_fact": "educational",
    "strong_hook": "podcast",
    "surprising_reaction": "gaming",
    "memorable_statement": "motivational",
    "storytelling_highlight": "cinematic_storytelling",
}

DOMAIN_KEYWORDS = {
    "chess": ["chess", "chessboard", "checkmate", "blunder", "pawn", "knight", "bishop", "rook", "queen", "king", "fork", "pin", "gambit", "castling", "elo", "e4", "d4", "nf3", "qh5", "move"],
    "podcast": ["podcast", "episode", "guest", "host", "interview", "conversation", "agree", "opinion", "audience"],
    "tutorial": ["tutorial", "step", "click", "install", "code", "screen", "demonstrate", "demo", "settings", "build", "create", "here you see"],
    "gaming": ["game", "gameplay", "match", "level", "boss", "clutch", "win", "lose", "rank", "fps", "stream"],
    "education": ["explain", "concept", "theory", "diagram", "example", "lesson", "study", "science", "history", "formula"],
    "cooking": ["recipe", "cook", "pan", "chop", "ingredients", "simmer", "bake", "taste", "plate", "kitchen"],
    "sports": ["goal", "score", "match", "player", "coach", "pass", "shot", "stadium", "championship"],
    "debate": ["debate", "argue", "counterpoint", "disagree", "claim", "evidence", "perspective"],
}

DANGLING_OPENERS = (
    "and ", "so ", "but ", "because ", "yeah ", "right,", "then ", "which ", "therefore ", "also ", "anyway ", "that's why ",
)

PAYOFF_CUES = (
    "that's why", "the result", "in the end", "lesson", "therefore", "that's how", "finally",
    "checkmate", "resigned", "works", "solved", "won", "remember", "key takeaway", "conclusion",
)

CRITERIA_WEIGHTS = {
    "narrative_completeness_context": 0.25,
    "hook_curiosity": 0.15,
    "retention_pacing": 0.15,
    "emotional_informational_payoff": 0.15,
    "speaker_visual_relevance": 0.15,
    "standalone_clarity": 0.10,
    "ending_quality": 0.05,
}

_WHISPER_MODEL_CACHE: Dict[str, Any] = {}


def _get_whisper_model() -> Any:
    model_name = settings.whisper_model or "base"
    if model_name in _WHISPER_MODEL_CACHE:
        return _WHISPER_MODEL_CACHE[model_name]
    from faster_whisper import WhisperModel

    local_model_dir = settings.storage_dir / "models" / f"faster-whisper-{model_name}"
    model_ref = str(local_model_dir) if (local_model_dir / "model.bin").exists() else model_name

    device = settings.whisper_device or "auto"
    compute_type = settings.whisper_compute_type or "auto"
    if device == "auto":
        device = "cpu"
    if compute_type == "auto":
        compute_type = "int8" if device == "cpu" else "float16"

    cpu_threads = min(12, max(4, os.cpu_count() or 4))
    model = WhisperModel(model_ref, device=device, compute_type=compute_type, cpu_threads=cpu_threads)
    _WHISPER_MODEL_CACHE[model_name] = model
    return model


def _compute_acoustic_signature(audio_slice: np.ndarray, sample_rate: int = 16000) -> Optional[np.ndarray]:
    if audio_slice.size < 800:
        return None
    rms = float(np.sqrt(np.mean(audio_slice ** 2)))
    if rms < 0.004:
        return None
    sample = audio_slice[: min(audio_slice.size, sample_rate * 4)]
    window = np.hanning(sample.size).astype(np.float32)
    spec = np.abs(np.fft.rfft(sample * window))
    freqs = np.fft.rfftfreq(sample.size, d=1.0 / sample_rate)
    spec_sum = float(np.sum(spec)) + 1e-8
    centroid = float(np.sum(freqs * spec) / spec_sum) / 4000.0
    low_band = float(np.sum(spec[(freqs >= 85) & (freqs <= 350)])) / spec_sum
    mid_band = float(np.sum(spec[(freqs > 350) & (freqs <= 2000)])) / spec_sum
    zcr = float(np.mean(np.abs(np.diff(np.signbit(sample))))) * 2.0
    return np.array([min(1.5, centroid), low_band * 3.0, mid_band * 2.0, zcr], dtype=np.float32)


def _diarize_segments_acoustically(
    full_audio_path: Path,
    segments: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Identify distinct speakers using acoustic voice-profile clustering + conversational turns."""
    if not segments:
        return []

    centroids: List[np.ndarray] = []
    counts: List[int] = []
    durations: List[float] = []

    try:
        wf = wave.open(str(full_audio_path), "rb")
        sr = wf.getframerate() or 16000
        total_frames = wf.getnframes()
    except Exception:
        wf = None
        sr = 16000
        total_frames = 0

    try:
        current_spk = 0
        for i, seg in enumerate(segments):
            sig = None
            if wf is not None:
                s_f = min(total_frames, max(0, int(seg["start"] * sr)))
                e_f = min(total_frames, max(s_f + 1, int(min(seg["end"], seg["start"] + 4.0) * sr)))
                if e_f > s_f:
                    wf.setpos(s_f)
                    pcm = wf.readframes(e_f - s_f)
                    arr = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                    sig = _compute_acoustic_signature(arr, sr)

            if i == 0:
                if sig is not None:
                    centroids.append(sig.copy())
                    counts.append(1)
                    durations.append(max(0.5, seg["end"] - seg["start"]))
                else:
                    centroids.append(np.array([0.4, 0.5, 0.5, 0.2], dtype=np.float32))
                    counts.append(1)
                    durations.append(max(0.5, seg["end"] - seg["start"]))
                seg["speaker"] = "Speaker 1"
                continue

            gap = seg["start"] - segments[i - 1]["end"]
            prev_q = segments[i - 1]["text"].strip().endswith("?")

            if sig is not None and centroids:
                dists = [float(np.linalg.norm(sig - c)) for c in centroids]
                best_idx = int(np.argmin(dists))
                best_dist = dists[best_idx]
                # Switch or spawn a new speaker only on real turn gaps or strong acoustic shift
                if (gap >= 0.65 or prev_q) and best_dist > 0.24 and len(centroids) < 3:
                    centroids.append(sig.copy())
                    counts.append(1)
                    durations.append(0.0)
                    current_spk = len(centroids) - 1
                elif gap >= 0.55 or prev_q or best_dist > 0.36:
                    current_spk = best_idx
                # Update running centroid smoothly
                c_n = counts[current_spk]
                centroids[current_spk] = (centroids[current_spk] * c_n + sig) / (c_n + 1)
                counts[current_spk] += 1
            else:
                if gap > 1.3 or prev_q:
                    current_spk = (current_spk + 1) % max(1, min(2, len(centroids) + 1))
                    if current_spk >= len(centroids):
                        centroids.append(np.array([0.45, 0.4, 0.6, 0.25], dtype=np.float32))
                        counts.append(0)
                        durations.append(0.0)
                counts[current_spk] += 1

            while len(durations) <= current_spk:
                durations.append(0.0)
            durations[current_spk] += max(0.3, seg["end"] - seg["start"])
            seg["speaker"] = f"Speaker {current_spk + 1}"
    finally:
        if wf is not None:
            wf.close()

    total_speech = max(1.0, sum(durations))
    speakers: List[Dict[str, Any]] = []
    for idx, dur in enumerate(durations):
        if counts[idx] == 0:
            continue
        speakers.append(
            {
                "id": f"Speaker {idx + 1}",
                "label": f"Speaker {idx + 1}",
                "segment_count": counts[idx],
                "total_seconds": round(dur, 1),
                "share_pct": round((dur / total_speech) * 100.0, 1),
            }
        )
    return speakers


def _transcribe_chunked(
    video_path: Path,
    video_id: str,
    duration: float,
    language: Optional[str],
    chunk_seconds: int,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Dict[str, Any]:
    """Transcribe video in memory-safe chunks using faster-whisper with word-level timestamps & diarization."""
    dirs = settings.ensure_directories()
    full_audio_path = dirs["audio"] / f"{video_id}.wav"
    if not full_audio_path.exists() or full_audio_path.stat().st_size < 4096:
        tmp_wav = dirs["audio"] / f"{video_id}.tmp.wav"
        extract_audio_wav(video_path, tmp_wav)
        tmp_wav.replace(full_audio_path)

    with db_session() as conn:
        conn.execute("UPDATE videos SET audio_path = ? WHERE id = ?", (str(full_audio_path), video_id))

    num_chunks = max(1, math.ceil(max(duration, 1.0) / max(60, chunk_seconds)))
    all_segments: List[Dict[str, Any]] = []
    detected_lang = language or "en"
    engine_used = "faster-whisper"

    try:
        model = _get_whisper_model()
    except Exception as exc:
        log_activity("warning", "analysis", f"faster-whisper load fallback: {exc}")
        model = None
        engine_used = "audio-energy-fallback"

    with wave.open(str(full_audio_path), "rb") as wf:
        sample_rate = wf.getframerate() or 16000
        total_frames = wf.getnframes()
        actual_audio_dur = total_frames / float(sample_rate)

        for idx in range(num_chunks):
            chunk_start = idx * chunk_seconds
            chunk_dur = min(float(chunk_seconds), max(1.0, actual_audio_dur - chunk_start))
            if chunk_dur <= 0.2:
                break

            base_pct = 15.0 + (idx / num_chunks) * 40.0
            if progress_cb:
                progress_cb(base_pct, f"Transcribing audio chunk {idx + 1}/{num_chunks}...")

            if model is not None:
                start_frame = min(total_frames, int(chunk_start * sample_rate))
                n_frames = min(total_frames - start_frame, int(chunk_dur * sample_rate))
                if n_frames <= 0:
                    continue
                wf.setpos(start_frame)
                raw_pcm = wf.readframes(n_frames)
                audio_np = np.frombuffer(raw_pcm, dtype=np.int16).astype(np.float32) / 32768.0
                lang_arg = None if (not language or language in ("auto", "hinglish", "mixed")) else language
                segs, info = model.transcribe(
                    audio_np,
                    language=lang_arg,
                    word_timestamps=True,
                    vad_filter=True,
                    beam_size=1,
                    condition_on_previous_text=False,
                )
                if idx == 0 and getattr(info, "language", None):
                    detected_lang = info.language
                seg_counter = 0
                for s in segs:
                    seg_counter += 1
                    if progress_cb and seg_counter % 30 == 0:
                        sub_pct = base_pct + min(1.0, float(s.end) / max(1.0, chunk_dur)) * (40.0 / num_chunks)
                        progress_cb(sub_pct, f"Transcribing chunk {idx + 1}/{num_chunks} ({int(chunk_start + float(s.end))}s)...")
                    words = []
                    for w in getattr(s, "words", None) or []:
                        words.append(
                            {
                                "word": (w.word or "").strip(),
                                "start": round(chunk_start + float(w.start), 3),
                                "end": round(chunk_start + float(w.end), 3),
                                "prob": round(float(getattr(w, "probability", 0.9)), 3),
                            }
                        )
                    text = (s.text or "").strip()
                    if not text:
                        continue
                    avg_prob = sum(w["prob"] for w in words) / max(1, len(words)) if words else 0.85
                    all_segments.append(
                        {
                            "id": len(all_segments),
                            "start": round(chunk_start + float(s.start), 3),
                            "end": round(chunk_start + float(s.end), 3),
                            "text": text,
                            "words": words,
                            "avg_prob": round(avg_prob, 3),
                            "uncertain": avg_prob < 0.58,
                            "speaker": "Speaker 1",
                        }
                    )
            else:
                all_segments.append(
                    {
                        "id": len(all_segments),
                        "start": round(chunk_start, 3),
                        "end": round(chunk_start + chunk_dur, 3),
                        "text": f"[Speech segment {idx + 1}: audio captured; Whisper weights unavailable]",
                        "words": [],
                        "avg_prob": 0.4,
                        "uncertain": True,
                        "speaker": "Speaker 1",
                    }
                )

    if progress_cb:
        progress_cb(57.0, "Running acoustic speaker diarization...")
    speakers = _diarize_segments_acoustically(full_audio_path, all_segments)
    full_text = " ".join(s["text"] for s in all_segments)
    return {
        "language": language or detected_lang,
        "full_text": full_text,
        "segments": all_segments,
        "speakers": speakers,
        "chunk_count": num_chunks,
        "engine_used": engine_used,
    }


def _detect_scenes_and_visuals(
    video_path: Path,
    video_id: str,
    duration: float,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Tuple[List[Dict[str, Any]], List[Path]]:
    """Run PySceneDetect (<=5m) or fast OpenCV histogram seek scan (>5m) + full visual semantic analysis."""
    if progress_cb:
        progress_cb(60.0, "Detecting visual scenes, speakers & screen/board objects...")

    dirs = settings.ensure_directories()
    keyframes: List[Path] = []
    scenes: List[Dict[str, Any]] = []
    scene_bounds: List[Tuple[float, float]] = []

    if duration <= 300.0:
        try:
            from scenedetect import ContentDetector, SceneManager, open_video

            video = open_video(str(video_path))
            scene_manager = SceneManager()
            scene_manager.add_detector(ContentDetector(threshold=28.0, min_scene_len=20))
            scene_manager.detect_scenes(video, frame_skip=2, show_progress=False)
            raw_scenes = scene_manager.get_scene_list()
            for start_tc, end_tc in raw_scenes:
                s_sec = start_tc.seconds
                e_sec = end_tc.seconds
                if e_sec - s_sec >= 0.8:
                    scene_bounds.append((round(s_sec, 2), round(e_sec, 2)))
        except Exception as exc:
            log_activity("warning", "analysis", f"PySceneDetect fallback to seek scan: {exc}")

    if not scene_bounds:
        cap = cv2.VideoCapture(str(video_path))
        n_samples = min(140, max(24, int(duration / 45.0))) if duration > 300.0 else min(40, max(10, int(duration / 5.0)))
        prev_hist: Optional[np.ndarray] = None
        prev_gray: Optional[np.ndarray] = None
        cur_start = 0.0
        sample_faces: List[int] = []
        sample_boxes: List[List[float]] = []
        sample_objects: List[Dict[str, Any]] = []
        sample_vtypes: List[str] = []
        sample_layouts: List[str] = []
        sample_motions: List[float] = []
        sample_bright: List[float] = []

        for i in range(n_samples):
            t = min(max(0.0, duration - 0.5), (i + 0.5) * (max(1.0, duration) / n_samples))
            if progress_cb and i % 15 == 0:
                progress_cb(60.0 + (i / n_samples) * 15.0, f"Scanning visual scenes & objects ({i + 1}/{n_samples})...")
            if not cap.isOpened():
                break
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            h, w = frame.shape[:2]
            small_w = 400
            small = cv2.resize(frame, (small_w, max(1, int(h * (small_w / max(1, w))))))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)

            brightness = float(np.mean(gray))
            motion_score = float(np.mean(cv2.absdiff(prev_gray, gray))) if (prev_gray is not None and prev_gray.shape == gray.shape) else 0.0
            sem = analyze_frame_semantics(small)

            sample_faces.append(sem["face_count"])
            if sem["face_boxes"] and not sample_boxes:
                sample_boxes = sem["face_boxes"]
            if sem["object_boxes"] and not sample_objects:
                sample_objects = sem["object_boxes"]
            sample_vtypes.append(sem["visual_type"])
            sample_layouts.append(sem["layout_type"])
            sample_motions.append(motion_score)
            sample_bright.append(brightness)

            if len(keyframes) < 4 and (i % max(1, n_samples // 4) == 0):
                kf_path = dirs["thumbnails"] / f"{video_id}_kf_{len(keyframes)}.jpg"
                cv2.imwrite(str(kf_path), frame)
                keyframes.append(kf_path)

            is_cut = False
            if prev_hist is not None:
                corr = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)
                if corr < 0.78 and (t - cur_start) >= 12.0:
                    is_cut = True
            if is_cut or i == n_samples - 1:
                end_t = round(duration if i == n_samples - 1 else t, 2)
                avg_fc = int(round(np.mean(sample_faces))) if sample_faces else 0
                avg_mot = float(np.mean(sample_motions)) if sample_motions else 0.0
                avg_br = float(np.mean(sample_bright)) if sample_bright else 128.0
                dom_vtype = max(set(sample_vtypes), key=sample_vtypes.count) if sample_vtypes else "wide_shot"
                dom_layout = max(set(sample_layouts), key=sample_layouts.count) if sample_layouts else "no_face"
                scenes.append(
                    {
                        "id": f"scn_{uuid.uuid4().hex[:12]}",
                        "scene_index": len(scenes),
                        "start_time": round(cur_start, 2),
                        "end_time": end_t,
                        "motion_score": round(avg_mot, 2),
                        "face_count": avg_fc,
                        "avg_brightness": round(avg_br, 1),
                        "face_boxes": sample_boxes,
                        "object_boxes": sample_objects,
                        "visual_type": dom_vtype,
                        "layout_type": dom_layout,
                        "description": f"Scene {len(scenes) + 1}: {dom_vtype.replace('_', ' ')} ({avg_fc} face(s), motion {avg_mot:.1f})",
                    }
                )
                cur_start = end_t
                sample_faces, sample_boxes, sample_objects, sample_vtypes, sample_layouts, sample_motions, sample_bright = [], [], [], [], [], [], []

            prev_hist = hist
            prev_gray = gray

        if cap.isOpened():
            cap.release()
        return scenes, keyframes

    cap = cv2.VideoCapture(str(video_path))
    max_inspect = min(len(scene_bounds), 80)
    prev_gray = None

    for idx, (s_t, e_t) in enumerate(scene_bounds):
        mid_t = (s_t + e_t) / 2.0
        sem: Dict[str, Any] = {
            "face_boxes": [],
            "face_count": 0,
            "object_boxes": [],
            "layout_type": "no_face",
            "visual_type": "wide_shot",
        }
        motion_score = 0.0
        brightness = 128.0

        if cap.isOpened() and idx < max_inspect:
            cap.set(cv2.CAP_PROP_POS_MSEC, mid_t * 1000.0)
            ok, frame = cap.read()
            if ok and frame is not None:
                h, w = frame.shape[:2]
                small_w = 480
                small = cv2.resize(frame, (small_w, max(1, int(h * (small_w / max(1, w))))))
                gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                brightness = float(np.mean(gray))
                if prev_gray is not None and prev_gray.shape == gray.shape:
                    motion_score = float(np.mean(cv2.absdiff(prev_gray, gray)))
                prev_gray = gray
                sem = analyze_frame_semantics(small)

                if len(keyframes) < 4 and (idx % max(1, len(scene_bounds) // 4) == 0):
                    kf_path = dirs["thumbnails"] / f"{video_id}_kf_{len(keyframes)}.jpg"
                    cv2.imwrite(str(kf_path), frame)
                    keyframes.append(kf_path)

        scenes.append(
            {
                "id": f"scn_{uuid.uuid4().hex[:12]}",
                "scene_index": idx,
                "start_time": s_t,
                "end_time": e_t,
                "motion_score": round(motion_score, 2),
                "face_count": sem["face_count"],
                "avg_brightness": round(brightness, 1),
                "face_boxes": sem["face_boxes"],
                "object_boxes": sem["object_boxes"],
                "visual_type": sem["visual_type"],
                "layout_type": sem["layout_type"],
                "description": f"Scene {idx + 1}: {sem['visual_type'].replace('_', ' ')} ({sem['face_count']} face(s), motion {motion_score:.1f})",
            }
        )

    if cap.isOpened():
        cap.release()
    return scenes, keyframes


def _detect_content_domain(title: str, full_text: str, scenes: List[Dict[str, Any]]) -> str:
    combined = f"{title} {full_text[:6000]}".lower()
    scores: Dict[str, int] = {}
    for dom, kws in DOMAIN_KEYWORDS.items():
        scores[dom] = sum(combined.count(kw) for kw in kws)

    # Visual signals reinforce domain
    vtypes = [s.get("visual_type", "") for s in scenes]
    if any("chessboard" in vt for vt in vtypes):
        scores["chess"] = scores.get("chess", 0) + 8
    if any("screen" in vt for vt in vtypes):
        scores["tutorial"] = scores.get("tutorial", 0) + 5
        scores["education"] = scores.get("education", 0) + 3
    if sum(1 for vt in vtypes if vt == "two_person_dialogue") >= max(1, len(vtypes) // 3):
        scores["podcast"] = scores.get("podcast", 0) + 4

    best_dom, best_val = max(scores.items(), key=lambda kv: kv[1])
    return best_dom if best_val >= 2 else "general"


def _build_unified_timeline(
    segments: List[Dict[str, Any]],
    scenes: List[Dict[str, Any]],
    yt_heatmap: List[Dict[str, Any]],
    domain: str,
) -> List[Dict[str, Any]]:
    """Build unified chronological timeline connecting speech, speakers, visuals, objects, and narrative roles."""
    timeline: List[Dict[str, Any]] = []
    for seg in segments:
        s_t, e_t = float(seg["start"]), float(seg["end"])
        overlapping = [sc for sc in scenes if sc["end_time"] >= s_t and sc["start_time"] <= e_t]
        sc = overlapping[0] if overlapping else (scenes[0] if scenes else {})
        text_low = seg["text"].lower()

        if "?" in seg["text"]:
            role = "question_or_hook"
        elif any(p in text_low for p in PAYOFF_CUES):
            role = "payoff_or_result"
        elif domain == "chess" and any(k in text_low for k in ("move", "checkmate", "blunder", "pawn", "knight", "bishop", "queen", "rook", "board")):
            role = "board_event_explanation"
        elif domain in ("tutorial", "education") and any(k in text_low for k in ("step", "click", "screen", "diagram", "example", "here")):
            role = "demonstration_step"
        else:
            role = "dialogue_development"

        yt_mentions = sum(
            int(b.get("mentions") or 0)
            for b in yt_heatmap
            if b["bucket_end"] >= s_t and b["bucket_start"] <= e_t
        )
        timeline.append(
            {
                "start": round(s_t, 2),
                "end": round(e_t, 2),
                "speaker": seg.get("speaker", "Speaker 1"),
                "text": seg["text"],
                "visual_type": sc.get("visual_type", "wide_shot"),
                "layout_type": sc.get("layout_type", "single_speaker"),
                "face_count": sc.get("face_count", 0),
                "object_labels": [o.get("label") for o in sc.get("object_boxes", [])],
                "motion_score": sc.get("motion_score", 0.0),
                "narrative_role": role,
                "comment_mentions": yt_mentions,
            }
        )
    return timeline


def _get_learning_multipliers() -> Dict[Tuple[str, str], float]:
    mults: Dict[Tuple[str, str], float] = {}
    with db_session() as conn:
        rows = conn.execute("SELECT category, key, score_multiplier, sample_count FROM learning_insights").fetchall()
        for r in rows:
            if int(r["sample_count"] or 0) >= 1:
                mults[(r["category"], r["key"])] = float(r["score_multiplier"])
    return mults


def _starts_with_dangling_context(text: str) -> bool:
    low = text.strip().lower()
    return any(low.startswith(prefix) for prefix in DANGLING_OPENERS)


def _build_story_candidates(
    segments: List[Dict[str, Any]],
    duration: float,
    min_dur: float = 20.0,
    pref_max: float = 75.0,
    hard_max: float = 120.0,
) -> List[Dict[str, Any]]:
    """Assemble context-complete story candidates (20-120s, never 10s random snippets)."""
    min_target = max(20.0, min_dur)
    if duration < 20.0:
        # Source video itself is < 20s; return single candidate flagged for review rather than making 10s cuts
        return []

    if not segments:
        windows: List[Dict[str, Any]] = []
        cur = 0.0
        step = min(60.0, max(25.0, duration / 3.0))
        while cur + min_target <= duration:
            end = min(duration, cur + step)
            windows.append(
                {
                    "start": round(cur, 2),
                    "end": round(end, 2),
                    "text": "",
                    "segments": [],
                    "speech_duration": 0.0,
                    "has_context_anchor": False,
                }
            )
            cur += max(25.0, step * 0.75)
        return windows[:20]

    candidates: List[Dict[str, Any]] = []
    n = len(segments)
    i = 0

    while i < n:
        # Walk backwards if segment i starts mid-thought with a dangling reference
        anchor_i = i
        back_steps = 0
        while anchor_i > 0 and back_steps < 3 and _starts_with_dangling_context(segments[anchor_i]["text"]):
            if (segments[i]["end"] - segments[anchor_i - 1]["start"]) <= pref_max:
                anchor_i -= 1
                back_steps += 1
            else:
                break

        win_start = float(segments[anchor_i]["start"])
        chosen_segs: List[Dict[str, Any]] = []
        j = anchor_i

        while j < n:
            seg = segments[j]
            chosen_segs.append(seg)
            cur_dur = float(seg["end"]) - win_start
            txt = seg["text"].strip()
            ends_sentence = txt.endswith((".", "!"))
            ends_question = txt.endswith("?")
            has_payoff = any(p in txt.lower() for p in PAYOFF_CUES)

            # Preferred window closure: >= 32s (or >= 22s if near end), complete thought, not ending mid-question
            if cur_dur >= 30.0 and ends_sentence and not ends_question:
                if has_payoff or cur_dur >= 45.0:
                    if cur_dur <= pref_max:
                        break
            if cur_dur >= pref_max and ends_sentence:
                break
            if cur_dur >= hard_max:
                if len(chosen_segs) > 1 and (float(seg["end"]) - win_start) > hard_max:
                    chosen_segs.pop()
                    j -= 1
                break
            j += 1

        j = min(j, n - 1)
        win_end = float(segments[j]["end"])
        win_dur = win_end - win_start

        if win_dur >= min_target:
            speech_dur = sum(max(0.2, float(s["end"]) - float(s["start"])) for s in chosen_segs)
            candidates.append(
                {
                    "start": round(win_start, 2),
                    "end": round(win_end, 2),
                    "text": " ".join(s["text"] for s in chosen_segs).strip(),
                    "segments": chosen_segs,
                    "speech_duration": round(speech_dur, 2),
                    "has_context_anchor": not _starts_with_dangling_context(chosen_segs[0]["text"]),
                }
            )

        # Advance cleanly without creating near-duplicate overlaps
        advance = max(1, int((j - i + 1) * 0.65))
        i += advance

    return candidates


def _score_story_candidate(
    cand: Dict[str, Any],
    scenes: List[Dict[str, Any]],
    yt_heatmap: List[Dict[str, Any]],
    learning_mults: Dict[Tuple[str, str], float],
    domain: str,
) -> Dict[str, Any]:
    text = cand["text"]
    start, end = float(cand["start"]), float(cand["end"])
    duration = max(1.0, end - start)
    segs = cand.get("segments") or []

    lower = text.lower()
    best_cat = "educational_moment"
    best_hits = 0
    matched_kw: List[str] = []
    for cat, kws in HIGHLIGHT_CATEGORIES:
        hits = [kw for kw in kws if kw in lower]
        if len(hits) > best_hits:
            best_hits = len(hits)
            best_cat = cat
            matched_kw = hits

    words = re.findall(r"\w+", text)
    word_count = len(words)
    wps = word_count / duration
    questions = text.count("?")
    exclamations = text.count("!")
    has_numbers = len(re.findall(r"\b\d+(?:\.\d+)?%?\b", text))
    speech_cov = float(cand.get("speech_duration", 0.0)) / duration

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 6]
    first_sent = sentences[0] if sentences else text[:80]
    last_sent = sentences[-1] if sentences else text[-80:]

    # 1. Narrative Completeness & Context (25%)
    ctx_score = 35.0
    if cand.get("has_context_anchor", True):
        ctx_score += 28.0
    if len(sentences) >= 3:
        ctx_score += 20.0
    if 28.0 <= duration <= 85.0:
        ctx_score += 17.0
    elif 20.0 <= duration < 28.0:
        ctx_score += 8.0
    ctx_score = min(100.0, ctx_score)

    # 2. Hook & Curiosity (15%)
    hook_words = ("secret", "why", "how", "mistake", "nobody", "stop", "what if", "wait", "actually", "truth")
    hook_hits = sum(1 for hw in hook_words if hw in first_sent.lower())
    hook_score = min(100.0, 42.0 + hook_hits * 16.0 + (18.0 if "?" in first_sent else 0.0) + min(15.0, questions * 5.0))

    # 3. Retention Potential & Pacing (15%)
    pacing_score = 88.0 if 1.8 <= wps <= 3.4 else (70.0 if 1.2 <= wps < 1.8 else 52.0)
    if speech_cov < 0.50:
        pacing_score -= 22.0
    pacing_score = max(15.0, min(100.0, pacing_score))

    # 4. Emotional or Informational Payoff (15%)
    has_payoff = any(p in lower for p in PAYOFF_CUES)
    payoff_score = min(100.0, 40.0 + best_hits * 12.0 + (22.0 if has_payoff else 0.0) + exclamations * 6.0 + has_numbers * 7.0)

    # 5. Speaker & Visual Relevance (15%)
    win_scenes = [s for s in scenes if s["end_time"] >= start and s["start_time"] <= end]
    max_faces = max((s.get("face_count", 0) for s in win_scenes), default=0)
    has_objects = any(bool(s.get("object_boxes")) for s in win_scenes)
    avg_motion = float(np.mean([s.get("motion_score", 0.0) for s in win_scenes])) if win_scenes else 0.0
    speakers_in_clip = {s.get("speaker", "Speaker 1") for s in segs}
    vis_score = 40.0
    if max_faces > 0:
        vis_score += 28.0
    if has_objects and domain in ("chess", "tutorial", "education", "gaming"):
        vis_score += 20.0
    if len(speakers_in_clip) >= 2:
        vis_score += 8.0
    vis_score = min(100.0, vis_score + min(12.0, avg_motion * 0.5))

    # 6. Standalone Clarity (10%)
    clarity_score = 45.0
    if word_count >= 35:
        clarity_score += 25.0
    if cand.get("has_context_anchor", True):
        clarity_score += 20.0
    if not any(s.get("uncertain") for s in segs):
        clarity_score += 10.0
    clarity_score = min(100.0, clarity_score)

    # 7. Ending Quality (5%)
    ends_cleanly = last_sent.endswith((".", "!")) and not last_sent.endswith("?")
    ending_score = 88.0 if ends_cleanly else (55.0 if last_sent.endswith("?") else 30.0)
    if any(p in last_sent.lower() for p in PAYOFF_CUES):
        ending_score = min(100.0, ending_score + 12.0)

    criteria_scores = {
        "narrative_completeness_context": round(ctx_score, 1),
        "hook_curiosity": round(hook_score, 1),
        "retention_pacing": round(pacing_score, 1),
        "emotional_informational_payoff": round(payoff_score, 1),
        "speaker_visual_relevance": round(vis_score, 1),
        "standalone_clarity": round(clarity_score, 1),
        "ending_quality": round(ending_score, 1),
    }

    weighted = sum(criteria_scores[k] * w for k, w in CRITERIA_WEIGHTS.items())

    # YouTube audience-referenced comment timestamp boost (strictly distinct from retention)
    yt_boost = 0.0
    comment_refs = 0
    for b in yt_heatmap:
        if b["bucket_end"] >= start and b["bucket_start"] <= end:
            yt_boost += float(b.get("weighted_score") or 0.0) * 2.2
            comment_refs += int(b.get("mentions") or 0)
    yt_boost = min(10.0, yt_boost)

    hook_type = "question_hook" if "?" in first_sent else ("stat_hook" if has_numbers > 0 else "statement_hook")
    dur_bucket = "short_20_35" if duration <= 35 else ("mid_35_75" if duration <= 75 else "ext_75_120")
    mult = (
        learning_mults.get(("topic", best_cat), 1.0)
        * learning_mults.get(("hook", hook_type), 1.0)
        * learning_mults.get(("duration", dur_bucket), 1.0)
    )

    # Hard rejection checks (integrity & context override virality)
    hard_rejected = False
    rejection_reasons: List[str] = []
    if duration < 20.0 or duration > 120.0:
        hard_rejected = True
        rejection_reasons.append(f"Duration {duration:.1f}s outside 20-120s story window")
    if word_count < 14 and len(segs) > 0:
        hard_rejected = True
        rejection_reasons.append("Insufficient spoken context (<14 words)")
    if len(segs) > 0 and speech_cov < 0.35:
        hard_rejected = True
        rejection_reasons.append("Excessive dead air (>65% silence)")
    if not cand.get("has_context_anchor", True) and len(sentences) < 2:
        hard_rejected = True
        rejection_reasons.append("Missing critical setup / starts mid-thought")

    final_score = round(min(99.5, max(10.0, (weighted + yt_boost) * mult)), 1)
    if hard_rejected:
        final_score = min(final_score, 39.0)

    # Weaknesses & recommendations
    weaknesses: List[str] = []
    improvements: List[str] = []
    if not ends_cleanly:
        weaknesses.append("Ending does not resolve with a firm statement or outcome.")
        improvements.append("Extend end timestamp by 3-6 seconds to include the concluding payoff.")
    if not cand.get("has_context_anchor", True):
        weaknesses.append("Opening relies on prior conversation context.")
        improvements.append("Include the preceding question or setup sentence at the start.")
    if max_faces == 0 and not has_objects:
        weaknesses.append("No clear close-up face or board/screen region detected.")
        improvements.append("Use stable wider framing rather than forced zooms.")
    if duration < 30.0:
        weaknesses.append("Slightly compact duration (<30s); verify viewers get full context.")

    # Narrative breakdown
    mid_idx = len(sentences) // 2
    narrative_breakdown = {
        "hook": first_sent[:160],
        "context": sentences[1][:180] if len(sentences) > 1 else first_sent[:160],
        "development": " ".join(sentences[1 : max(2, mid_idx + 1)])[:240] if len(sentences) > 2 else text[:200],
        "climax": sentences[mid_idx][:180] if sentences else "",
        "payoff": last_sent[:180],
    }

    title_cand = next(
        (s for s in sentences if len(s) >= 16 and not _starts_with_dangling_context(s)),
        first_sent,
    )
    suggested_title = title_cand[:68].rstrip(".,;:")
    if len(title_cand) > 68:
        suggested_title = suggested_title.rsplit(" ", 1)[0] + "..."

    reasons = []
    if ctx_score >= 75:
        reasons.append("Complete standalone setup, development, and payoff")
    if matched_kw:
        reasons.append(f"Strong {best_cat.replace('_', ' ')} signals ({', '.join(matched_kw[:3])})")
    if comment_refs > 0:
        reasons.append(f"Audience-referenced {comment_refs}x in YouTube comment timestamps")
    if has_objects and domain in ("chess", "tutorial", "education"):
        reasons.append(f"Visual {domain} board/screen context available for cutaway sequencing")
    if max_faces > 0:
        reasons.append(f"{len(speakers_in_clip)} speaker(s) with clear facial presence")
    if not reasons:
        reasons.append("Coherent conversational arc with natural sentence boundaries")

    # Pick domain-appropriate style
    style = STYLE_BY_CATEGORY.get(best_cat, "podcast")
    if domain == "chess":
        style = "commentary"
    elif domain in ("tutorial", "education"):
        style = "educational"
    elif domain == "gaming":
        style = "gaming"

    return {
        "category": best_cat,
        "ai_score": final_score,
        "criteria_scores": criteria_scores,
        "narrative_breakdown": narrative_breakdown,
        "weaknesses": weaknesses,
        "recommended_improvements": improvements,
        "hard_rejected": 1 if hard_rejected else 0,
        "rejection_reason": "; ".join(rejection_reasons),
        "reason": "; ".join(reasons),
        "suggested_title": suggested_title or f"Story at {int(start // 60)}:{int(start % 60):02d}",
        "suggested_editing_style": style,
        "hook_type": hook_type,
        "youtube_boost_score": round(yt_boost, 2),
        "comment_refs_count": comment_refs,
    }


def analyze_video_pipeline(
    job_id: str,
    video_id: str,
    payload: Dict[str, Any],
    progress_cb: Callable[[float, str], None],
) -> Dict[str, Any]:
    """Full contextual AI Video Understanding pipeline."""
    with db_session() as conn:
        v_row = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not v_row:
            raise ValueError(f"Video {video_id} not found")
        video = dict(v_row)

    raw_path = str(video.get("file_path") or "").strip()
    file_path = Path(raw_path) if raw_path else Path("")
    if not raw_path or not file_path.is_file():
        raise FileNotFoundError(f"Source video file is not ready or missing: {raw_path or video['status']}")

    with db_session() as conn:
        conn.execute("UPDATE videos SET status = 'analyzing', updated_at = ? WHERE id = ?", (utc_now_iso(), video_id))

    try:
        progress_cb(5.0, "Probing video metadata & streams...")
        info = probe_video(file_path)
        duration = info["duration_seconds"] or float(video.get("duration_seconds") or 0)
        with db_session() as conn:
            conn.execute(
                """
                UPDATE videos
                SET duration_seconds = ?, width = ?, height = ?, fps = ?, file_size_bytes = ?, format = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    duration,
                    info["width"],
                    info["height"],
                    info["fps"],
                    info["file_size_bytes"],
                    info["format"],
                    utc_now_iso(),
                    video_id,
                ),
            )

        chunk_seconds = int(payload.get("chunk_seconds") or get_app_setting("chunk_seconds", settings.processing_chunk_seconds))
        language = payload.get("language") or get_app_setting("default_language", "en")
        force_transcribe = bool(payload.get("force_transcribe", False))

        dirs = settings.ensure_directories()
        existing_t = None
        if not force_transcribe:
            with db_session() as conn:
                t_row = conn.execute("SELECT * FROM transcripts WHERE video_id = ?", (video_id,)).fetchone()
                if t_row:
                    existing_t = dict(t_row)

        if existing_t and json.loads(existing_t.get("segments_json") or "[]"):
            progress_cb(30.0, "Reusing cached transcript & refreshing speaker diarization...")
            cached_segs = json.loads(existing_t["segments_json"])
            wav_path = Path(video.get("audio_path") or (dirs["audio"] / f"{video_id}.wav"))
            speakers = _diarize_segments_acoustically(wav_path, cached_segs) if wav_path.is_file() else []
            t_data = {
                "language": existing_t["language"] or language,
                "full_text": existing_t["full_text"],
                "segments": cached_segs,
                "speakers": speakers,
                "chunk_count": existing_t.get("chunk_count") or 1,
                "engine_used": existing_t.get("engine_used") or "faster-whisper",
            }
        else:
            progress_cb(12.0, "Extracting audio & running chunked speech transcription...")
            t_data = _transcribe_chunked(file_path, video_id, duration, language, chunk_seconds, progress_cb)

        transcript_json_path = dirs["transcripts"] / f"{video_id}.json"
        transcript_json_path.write_text(json.dumps(t_data, indent=2, ensure_ascii=False), encoding="utf-8")

        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO transcripts (id, video_id, language, full_text, segments_json, chunk_count, engine_used, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    language=excluded.language, full_text=excluded.full_text,
                    segments_json=excluded.segments_json, chunk_count=excluded.chunk_count,
                    engine_used=excluded.engine_used, created_at=excluded.created_at
                """,
                (
                    f"trn_{uuid.uuid4().hex[:12]}",
                    video_id,
                    t_data["language"],
                    t_data["full_text"],
                    json.dumps(t_data["segments"], ensure_ascii=False),
                    t_data["chunk_count"],
                    t_data["engine_used"],
                    utc_now_iso(),
                ),
            )

        scenes, keyframes = _detect_scenes_and_visuals(file_path, video_id, duration, progress_cb)
        domain = _detect_content_domain(video["title"], t_data["full_text"], scenes)

        with db_session() as conn:
            conn.execute("DELETE FROM scenes WHERE video_id = ?", (video_id,))
            for sc in scenes:
                conn.execute(
                    """
                    INSERT INTO scenes (
                        id, video_id, scene_index, start_time, end_time, motion_score,
                        face_count, avg_brightness, face_boxes_json, object_boxes_json,
                        visual_type, layout_type, description
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sc["id"],
                        video_id,
                        sc["scene_index"],
                        sc["start_time"],
                        sc["end_time"],
                        sc["motion_score"],
                        sc["face_count"],
                        sc["avg_brightness"],
                        json.dumps(sc["face_boxes"]),
                        json.dumps(sc.get("object_boxes", [])),
                        sc.get("visual_type", "wide_shot"),
                        sc.get("layout_type", "single_speaker"),
                        sc["description"],
                    ),
                )

        progress_cb(78.0, "Building unified timeline & scoring story candidates...")
        yt_heatmap: List[Dict[str, Any]] = []
        with db_session() as conn:
            yt_row = conn.execute("SELECT heatmap_json FROM youtube_intel WHERE video_id = ?", (video_id,)).fetchone()
            if yt_row:
                yt_heatmap = json.loads(yt_row["heatmap_json"] or "[]")

        timeline = _build_unified_timeline(t_data["segments"], scenes, yt_heatmap, domain)
        learning_mults = _get_learning_multipliers()
        min_dur = max(20.0, float(get_app_setting("preferred_min_duration", 25)))
        pref_max = min(95.0, max(45.0, float(get_app_setting("preferred_max_duration", 75))))
        hard_max = min(120.0, float(get_app_setting("extended_max_duration", 120)))

        # Story-candidate extraction with fallback floor if very short speech turns yield few >20s arcs
        candidates = _build_story_candidates(t_data["segments"], duration, min_dur=min_dur, pref_max=pref_max, hard_max=hard_max)
        scored_highlights: List[Dict[str, Any]] = []

        for w in candidates:
            meta = _score_story_candidate(w, scenes, yt_heatmap, learning_mults, domain)
            scored_highlights.append(
                {
                    "id": f"hl_{uuid.uuid4().hex[:12]}",
                    "video_id": video_id,
                    "start_time": w["start"],
                    "end_time": w["end"],
                    "duration": round(w["end"] - w["start"], 2),
                    "transcript": w["text"] or "Visual story segment",
                    **meta,
                }
            )

        # Optional multimodal LLM refinement (Ollama, OpenAI, Gemini, Anthropic)
        if llm_client.is_external_configured() and scored_highlights:
            progress_cb(88.0, f"Refining narrative story ranking with {settings.llm_provider}...")
            top_preview = [
                {
                    "id": h["id"],
                    "start": h["start_time"],
                    "end": h["end_time"],
                    "transcript": h["transcript"][:600],
                    "initial_category": h["category"],
                    "criteria_scores": h["criteria_scores"],
                }
                for h in sorted(scored_highlights, key=lambda x: x["ai_score"], reverse=True)[:10]
            ]
            llm_res = llm_client.complete_json(
                system_prompt=(
                    "You are a senior short-form narrative editor. Evaluate each candidate segment for standalone story completeness, "
                    "context, hook, payoff, and clarity. Never invent dialogue or events. Return a JSON array with objects: "
                    "id, category, ai_score (0-100), reason, suggested_title, suggested_editing_style, weaknesses (array), recommended_improvements (array)."
                ),
                user_prompt=f"Domain: {domain}\nVideo title: {video['title']}\nCandidates:\n{json.dumps(top_preview)}",
                image_paths=keyframes if payload.get("include_vision", True) else None,
            )
            if isinstance(llm_res, list):
                by_id = {str(item.get("id")): item for item in llm_res if isinstance(item, dict)}
                for h in scored_highlights:
                    if h["id"] in by_id and not h["hard_rejected"]:
                        upd = by_id[h["id"]]
                        h["category"] = upd.get("category", h["category"])
                        if isinstance(upd.get("ai_score"), (int, float)):
                            h["ai_score"] = round(0.45 * h["ai_score"] + 0.55 * float(upd["ai_score"]), 1)
                        h["reason"] = upd.get("reason") or h["reason"]
                        h["suggested_title"] = upd.get("suggested_title") or h["suggested_title"]
                        h["suggested_editing_style"] = upd.get("suggested_editing_style") or h["suggested_editing_style"]
                        if isinstance(upd.get("weaknesses"), list):
                            h["weaknesses"] = upd["weaknesses"]
                        if isinstance(upd.get("recommended_improvements"), list):
                            h["recommended_improvements"] = upd["recommended_improvements"]

        scored_highlights.sort(key=lambda x: (x["hard_rejected"], -x["ai_score"]))

        with db_session() as conn:
            conn.execute("DELETE FROM highlights WHERE video_id = ?", (video_id,))
            for h in scored_highlights[:35]:
                conn.execute(
                    """
                    INSERT INTO highlights (
                        id, video_id, start_time, end_time, duration, transcript, category,
                        ai_score, reason, suggested_title, suggested_editing_style, hook_type,
                        youtube_boost_score, comment_refs_count, selected_for_cycle,
                        criteria_scores_json, narrative_breakdown_json, weaknesses_json,
                        improvements_json, hard_rejected, rejection_reason, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        h["id"],
                        video_id,
                        h["start_time"],
                        h["end_time"],
                        h["duration"],
                        h["transcript"],
                        h["category"],
                        h["ai_score"],
                        h["reason"],
                        h["suggested_title"],
                        h["suggested_editing_style"],
                        h["hook_type"],
                        h["youtube_boost_score"],
                        h["comment_refs_count"],
                        json.dumps(h["criteria_scores"]),
                        json.dumps(h["narrative_breakdown"]),
                        json.dumps(h["weaknesses"]),
                        json.dumps(h["recommended_improvements"]),
                        h["hard_rejected"],
                        h["rejection_reason"],
                        utc_now_iso(),
                    ),
                )
            conn.execute(
                """
                UPDATE videos
                SET status = 'analyzed', content_domain = ?, timeline_json = ?, speakers_json = ?,
                    error_message = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    domain,
                    json.dumps(timeline[:600], ensure_ascii=False),
                    json.dumps(t_data["speakers"], ensure_ascii=False),
                    utc_now_iso(),
                    video_id,
                ),
            )

        progress_cb(100.0, f"Analysis complete ({domain}): {len(scored_highlights[:35])} story candidates evaluated")
        log_activity(
            "info",
            "analysis",
            f"Analyzed '{video['title']}' [{domain}] ({duration:.1f}s): {len(scored_highlights[:35])} candidates, {len(t_data['speakers'])} speaker(s)",
            {"video_id": video_id, "domain": domain},
        )
        return {
            "video_id": video_id,
            "domain": domain,
            "speakers": t_data["speakers"],
            "highlights_count": len(scored_highlights[:35]),
            "language": t_data["language"],
        }
    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                "UPDATE videos SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (str(exc), utc_now_iso(), video_id),
            )
        raise
