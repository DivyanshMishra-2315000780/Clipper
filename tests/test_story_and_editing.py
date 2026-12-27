"""Acceptance Tests 3, 4, 5, 9 + Story Duration Policy & Interactive Subtitle Editing."""

from __future__ import annotations

import json
import time
import uuid
import wave
from pathlib import Path

import cv2
import numpy as np
from fastapi.testclient import TestClient

from backend.config import settings
from backend.database import db_session, init_db, utc_now_iso
from backend.main import app
from backend.services.shot_planner import build_shot_plan
from backend.services.video_analysis import (
    _build_story_candidates,
    _detect_content_domain,
    _diarize_segments_acoustically,
)
from backend.utils.ffmpeg_helper import run_ffmpeg
from backend.utils.vision_helper import analyze_frame_semantics


def _draw_chess_frame(w: int = 960, h: int = 540) -> np.ndarray:
    """Create a realistic synthetic chess stream frame: player on left, opponent on right, 8x8 board center."""
    img = np.full((h, w, 3), (22, 26, 36), dtype=np.uint8)
    # Two warm skin-toned speaker portraits (left & right)
    cv2.ellipse(img, (130, 180), (48, 62), 0, 0, 360, (135, 165, 220), -1)
    cv2.ellipse(img, (830, 180), (48, 62), 0, 0, 360, (130, 160, 215), -1)
    # 8x8 chessboard in the center [280..680, 70..470]
    bx, by, bs = 280, 70, 400
    sq = bs // 8
    for r in range(8):
        for c in range(8):
            col = (235, 232, 220) if (r + c) % 2 == 0 else (75, 115, 70)
            cv2.rectangle(img, (bx + c * sq, by + r * sq), (bx + (c + 1) * sq, by + (r + 1) * sq), col, -1)
    cv2.rectangle(img, (bx, by), (bx + bs, by + bs), (255, 255, 255), 2)
    return img


def _draw_podcast_frame(w: int = 960, h: int = 540) -> np.ndarray:
    img = np.full((h, w, 3), (18, 22, 34), dtype=np.uint8)
    cv2.ellipse(img, (240, 210), (70, 88), 0, 0, 360, (140, 170, 225), -1)
    cv2.ellipse(img, (720, 210), (70, 88), 0, 0, 360, (132, 162, 218), -1)
    return img


def _draw_tutorial_frame(w: int = 960, h: int = 540) -> np.ndarray:
    img = np.full((h, w, 3), (20, 24, 34), dtype=np.uint8)
    # Instructor portrait on left
    cv2.ellipse(img, (150, 220), (55, 72), 0, 0, 360, (140, 170, 225), -1)
    # Screen / code / diagram window on right [280..910, 60..470]
    cv2.rectangle(img, (280, 60), (910, 470), (242, 245, 250), -1)
    cv2.rectangle(img, (280, 60), (910, 110), (50, 75, 130), -1)
    for line_y in range(135, 430, 32):
        cv2.line(img, (310, line_y), (850, line_y), (60, 80, 120), 4)
    return img


def _make_video_from_frame(frame: np.ndarray, out_mp4: Path, duration: float = 36.0) -> Path:
    img_path = out_mp4.with_suffix(".png")
    cv2.imwrite(str(img_path), frame)
    run_ffmpeg(
        [
            "-loop", "1", "-i", str(img_path),
            "-f", "lavfi", "-i", f"sine=frequency=320:sample_rate=44100:duration={duration}",
            "-t", f"{duration}",
            "-r", "24", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(out_mp4),
        ]
    )
    img_path.unlink(missing_ok=True)
    return out_mp4


def test_chess_podcast_tutorial_and_policies(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test_story.db"))

    # 1. Story duration policy: never generate <20s random clips
    short_segs = [{"id": 0, "start": 0.0, "end": 10.0, "text": "Ten seconds random clip.", "speaker": "Speaker 1"}]
    assert _build_story_candidates(short_segs, duration=10.0, min_dur=20.0) == []

    # 2. Test 3: Chess video domain + visual object detection + logical shot sequence
    chess_frame = _draw_chess_frame()
    sem_chess = analyze_frame_semantics(chess_frame)
    assert sem_chess["face_count"] >= 2
    assert any(o["label"] == "chessboard_or_game" for o in sem_chess["object_boxes"]), f"Chessboard not detected: {sem_chess}"
    assert sem_chess["visual_type"] == "chessboard_and_players"

    chess_mp4 = _make_video_from_frame(chess_frame, tmp_path / "chess_test.mp4", duration=36.0)
    chess_segs = [
        {"start": 0.0, "end": 8.0, "text": "Watch this crazy moment in our chess game right now.", "speaker": "Speaker 1"},
        {"start": 8.0, "end": 22.0, "text": "He played knight takes pawn on e4, sacrificing the queen on the board!", "speaker": "Speaker 1"},
        {"start": 22.0, "end": 30.0, "text": "Wait what a blunder, oh my god he missed checkmate!", "speaker": "Speaker 2"},
        {"start": 30.0, "end": 36.0, "text": "That is how the rook checkmate ended the match.", "speaker": "Speaker 1"},
    ]
    assert _detect_content_domain("Chess Match Analysis", " ".join(s["text"] for s in chess_segs), [{"visual_type": sem_chess["visual_type"]}]) == "chess"

    chess_plan = build_shot_plan(chess_mp4, 0.0, 36.0, chess_segs, domain="chess")
    assert chess_plan["valid"] is True
    visuals_used = {s["selected_visual"] for s in chess_plan["shots"]}
    assert "chessboard" in visuals_used, f"Expected chessboard shot in chess plan: {chess_plan['shots']}"
    assert ("active_speaker" in visuals_used or "listener_reaction" in visuals_used), "Expected speaker/reaction shots alongside board"
    assert chess_plan["shots"][0]["selected_visual"] == "active_speaker"

    # 3. Test 4: Podcast acoustic diarization (distinct low-pitch vs high-pitch voices) + shot sequence
    sr = 16000
    t = np.linspace(0, 6.0, sr * 6, endpoint=False, dtype=np.float32)
    voice1 = (0.3 * np.sin(2 * np.pi * 150 * t)).astype(np.float32)
    silence = np.zeros(sr, dtype=np.float32)
    voice2 = (0.3 * np.sin(2 * np.pi * 1100 * t)).astype(np.float32)
    mixed = np.concatenate([voice1, silence, voice2])
    wav_diar = tmp_path / "diar.wav"
    with wave.open(str(wav_diar), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes((mixed * 32767).astype(np.int16).tobytes())

    diar_segs = [
        {"start": 0.0, "end": 5.8, "text": "What do you think happened next?"},
        {"start": 7.0, "end": 12.8, "text": "Honestly everything changed right there."},
    ]
    spks = _diarize_segments_acoustically(wav_diar, diar_segs)
    assert len(spks) == 2
    assert diar_segs[0]["speaker"] != diar_segs[1]["speaker"]

    pod_mp4 = _make_video_from_frame(_draw_podcast_frame(), tmp_path / "podcast_test.mp4", duration=32.0)
    pod_segs = [
        {"start": 0.0, "end": 10.0, "text": "Why do creators quit too early?", "speaker": "Speaker 1"},
        {"start": 10.0, "end": 24.0, "text": "Because they chase views instead of clear storytelling.", "speaker": "Speaker 2"},
        {"start": 24.0, "end": 32.0, "text": "Wow, that explains everything!", "speaker": "Speaker 1"},
    ]
    pod_plan = build_shot_plan(pod_mp4, 0.0, 32.0, pod_segs, domain="podcast")
    assert pod_plan["valid"] is True
    assert any(s["speaker_id"] == "Speaker 1" for s in pod_plan["shots"])
    assert any(s["speaker_id"] == "Speaker 2" for s in pod_plan["shots"])

    # 4. Test 5: Tutorial screen detection + instructor -> screen_demo -> instructor sequence
    tut_frame = _draw_tutorial_frame()
    sem_tut = analyze_frame_semantics(tut_frame)
    assert any(o["label"] == "screen_or_diagram" for o in sem_tut["object_boxes"])
    tut_mp4 = _make_video_from_frame(tut_frame, tmp_path / "tutorial_test.mp4", duration=32.0)
    tut_segs = [
        {"start": 0.0, "end": 8.0, "text": "Today I will show you how to automate local video editing.", "speaker": "Speaker 1"},
        {"start": 8.0, "end": 22.0, "text": "Look at the screen here: click step one in the diagram menu to start.", "speaker": "Speaker 1"},
        {"start": 22.0, "end": 32.0, "text": "And that is the final result you get.", "speaker": "Speaker 1"},
    ]
    tut_plan = build_shot_plan(tut_mp4, 0.0, 32.0, tut_segs, domain="tutorial")
    assert tut_plan["valid"] is True
    tut_visuals = [s["selected_visual"] for s in tut_plan["shots"]]
    assert "screen_demo" in tut_visuals
    assert "active_speaker" in tut_visuals

    # 5. Test 9: Crash Recovery + Interactive Subtitle Editing via API
    init_db()
    with db_session() as conn:
        conn.execute(
            "INSERT INTO jobs (id, job_type, target_id, status, attempts, max_attempts, created_at) VALUES (?, 'analyze_video', 'vid_x', 'running', 1, 3, ?)",
            ("job_crash_1", utc_now_iso()),
        )
    # Re-running init_db simulates application restart recovery
    init_db()
    with db_session() as conn:
        rec_job = conn.execute("SELECT status, stage_message FROM jobs WHERE id = 'job_crash_1'").fetchone()
        assert rec_job["status"] == "queued"
        assert "Recovered after restart" in rec_job["stage_message"]
        conn.execute("DELETE FROM jobs WHERE id = 'job_crash_1'")

    # Test interactive subtitle cue editing + re-render via PATCH /api/clips/{clip_id}
    with TestClient(app) as client:
        with open(pod_mp4, "rb") as fh:
            up = client.post("/api/videos/upload", files={"files": ("podcast_test.mp4", fh, "video/mp4")}, data={"auto_analyze": "false"})
        assert up.status_code == 200
        vid_id = up.json()["uploaded"][0]["video"]["id"]

        # Seed transcript + 1 ready clip directly so we test subtitle cue edit re-render deterministically
        clip_id = f"clip_{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        with db_session() as conn:
            conn.execute(
                "UPDATE videos SET status = 'analyzed', content_domain = 'podcast' WHERE id = ?",
                (vid_id,),
            )
            conn.execute(
                "INSERT INTO transcripts (id, video_id, language, full_text, segments_json, chunk_count, engine_used, created_at) VALUES (?, ?, 'en', 'Hello world test.', ?, 1, 'test', ?)",
                (f"trn_{uuid.uuid4().hex[:8]}", vid_id, json.dumps(pod_segs), now),
            )
            conn.execute(
                """
                INSERT INTO clips (
                    id, video_id, cycle_id, clip_index, purpose, title, start_time, end_time,
                    duration, editing_style, subtitle_preset, language, status, created_at, updated_at
                ) VALUES (?, ?, 'cyc_test', 1, 'hook_opener', 'Test Clip', 0.0, 32.0, 32.0, 'podcast', 'viral_podcast', 'en', 'ready', ?, ?)
                """,
                (clip_id, vid_id, now, now),
            )

        edited_cues = [
            {"id": 1, "start": 0.5, "end": 4.0, "text": "Edited opening hook caption!", "speaker": "Speaker 1"},
            {"id": 2, "start": 10.2, "end": 14.5, "text": "Storytelling always wins.", "speaker": "Speaker 2"},
        ]
        patch_r = client.patch(
            f"/api/clips/{clip_id}",
            json={
                "subtitle_cues": edited_cues,
                "subtitle_config": {"font_size": 68, "highlight_hex": "#38BDF8", "position": "lower", "animate_scale": True},
            },
        )
        assert patch_r.status_code == 200
        job_id = patch_r.json()["job"]["id"]
        deadline = time.time() + 120
        final_j = None
        while time.time() < deadline:
            jobs = client.get("/api/jobs").json()
            match = [j for j in jobs if j["id"] == job_id]
            if match and match[0]["status"] in ("completed", "failed"):
                final_j = match[0]
                break
            time.sleep(0.8)
        assert final_j and final_j["status"] == "completed", f"Subtitle edit render failed: {final_j}"

        updated_clip = next(c for c in client.get(f"/api/clips?video_id={vid_id}").json() if c["id"] == clip_id)
        assert updated_clip["subtitle_cues"][0]["text"] == "Edited opening hook caption!"
        assert updated_clip["quality_report"]["passed"] is True
        assert Path(updated_clip["subtitle_srt_path"]).read_text(encoding="utf-8").find("Edited opening hook caption!") != -1

        client.delete(f"/api/videos/{vid_id}")
