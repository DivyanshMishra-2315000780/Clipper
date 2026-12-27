"""ClipForge AI End-to-End Acceptance Test Suite (Section 19)."""

from __future__ import annotations

import os
import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import settings
from backend.database import db_session, init_db
from backend.main import app
from backend.services.publishing_manager import can_execute_publish, get_publishing_auth_status
from backend.services.youtube_intel import TIMESTAMP_RE, _score_comment_sentiment, parse_timestamp_seconds
from backend.utils.ffmpeg_helper import get_ffmpeg_bins, probe_video, run_ffmpeg


def _create_spoken_test_video(out_mp4: Path) -> Path:
    """Create a multi-scene 110s spoken-word MP4 using Windows SpeechSynthesizer + FFmpeg."""
    wav_path = out_mp4.with_suffix(".wav")
    script = (
        "Here is the biggest secret nobody talks about when building AI tools. "
        "Why do ninety percent of creators quit in month one? Because they overcomplicate the workflow! "
        "Remember this rule: focus on one strong hook, tell an unforgettable story, and never cut sentences midway. "
        "In 2026, short-form storytelling combined with deep educational breakdowns drives massive organic retention. "
        "Wait what happened next was unexpected: when we removed dead silence and added animated captions, "
        "engagement jumped by forty percent in just two weeks! Let me explain the exact three-step framework."
    )
    ps_cmd = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{wav_path}'); "
        f"$s.Speak('{script} {script} {script} {script} {script}'); "
        "$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], check=True, timeout=60)

    info_wav = probe_video(wav_path)
    dur = max(110.0, info_wav["duration_seconds"] or 115.0)

    # Create 3 distinct visual scenes (color shifts + animated grid) so PySceneDetect detects scene cuts
    run_ffmpeg(
        [
            "-f", "lavfi", "-i", f"testsrc=size=1280x720:rate=24:duration={dur/3:.2f}",
            "-f", "lavfi", "-i", f"color=c=0x1E293B:size=1280x720:rate=24:duration={dur/3:.2f}",
            "-f", "lavfi", "-i", f"smptebars=size=1280x720:rate=24:duration={dur/3:.2f}",
            "-i", str(wav_path),
            "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
            "-map", "[v]", "-map", "3:a",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(out_mp4),
        ]
    )
    wav_path.unlink(missing_ok=True)
    return out_mp4


def _create_60min_test_video(out_mp4: Path) -> Path:
    """Create a real 60-minute (3600s) lightweight MP4 to verify chunked upload & 60-min chunked analysis."""
    run_ffmpeg(
        [
            "-f", "lavfi", "-i", "color=c=0x0F172A:s=320x240:r=2:d=3600",
            "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=16000:duration=3600",
            "-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage", "-crf", "35",
            "-c:a", "aac", "-b:a", "32k",
            str(out_mp4),
        ],
        timeout=120,
    )
    return out_mp4


def _wait_for_job(client: TestClient, job_id: str, timeout_s: int = 300) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        jobs = client.get("/api/jobs").json()
        for j in jobs:
            if j["id"] == job_id:
                if j["status"] in ("completed", "failed", "cancelled"):
                    return j
        time.sleep(1.0)
    raise TimeoutError(f"Job {job_id} did not finish within {timeout_s}s")


def test_full_acceptance_workflow(tmp_path: Path, monkeypatch, request):
    # Isolate acceptance test DB so user's existing library is untouched
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "test_clipforge.db"))
    # Use tiny whisper model during automated acceptance test for faster local execution
    model = Path(os.environ.get("CLIPPER_TEST_MODEL", "storage/models/faster-whisper-tiny")).resolve()
    assert (model / "model.bin").is_file(), "Set CLIPPER_TEST_MODEL to a local faster-whisper directory"
    monkeypatch.setattr(settings, "whisper_model", str(model))
    # Ensure FFmpeg & storage dirs
    f_bin, _ = get_ffmpeg_bins()
    assert f_bin
    dirs = settings.ensure_directories()
    for folder in ["originals", "audio", "transcripts", "clips", "subtitles", "thumbnails", "exports", "longform", "chunks"]:
        assert dirs[folder].exists()

    spoken_mp4 = _create_spoken_test_video(tmp_path / "spoken_demo.mp4")
    long60_mp4 = _create_60min_test_video(tmp_path / "sixty_minute_test.mp4")
    assert probe_video(long60_mp4)["duration_seconds"] >= 3590.0

    with TestClient(app) as client:
        # 1. Health & Dashboard
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["ffmpeg_available"] is True

        # 2. Error handling: invalid format upload rejected
        bad = client.post("/api/videos/upload", files={"files": ("bad.txt", b"not a video", "text/plain")})
        assert bad.status_code == 400

        # Regression check: probe_video('') must raise FileNotFoundError (not resolve to '.')
        with pytest.raises(FileNotFoundError):
            probe_video("")

        # 3. Chunked Resumable Upload of 60-minute video
        size60 = long60_mp4.stat().st_size
        init_r = client.post("/api/videos/upload/chunked/init", json={"filename": "sixty_minute_test.mp4", "total_size": size60, "chunk_size": 2 * 1024 * 1024})
        assert init_r.status_code == 200
        up_id = init_r.json()["upload_id"]
        with open(long60_mp4, "rb") as fh:
            idx = 0
            while chunk := fh.read(2 * 1024 * 1024):
                cr = client.post(
                    f"/api/videos/upload/chunked/{up_id}/chunk",
                    data={"chunk_index": str(idx)},
                    files={"chunk": ("part", chunk, "application/octet-stream")},
                )
                assert cr.status_code == 200
                idx += 1
        comp_r = client.post(f"/api/videos/upload/chunked/{up_id}/complete?auto_analyze=false")
        assert comp_r.status_code == 200
        vid60_id = comp_r.json()["video"]["id"]
        assert not comp_r.json()["video"]["rights_verified"]
        assert client.post(f"/api/videos/upload/chunked/{up_id}/complete").status_code == 409
        assert comp_r.json()["video"]["duration_seconds"] >= 3590.0

        # Run chunked analysis on 60-min video (using real local speech weights)
        # Note: use 1800s chunks -> 2 chunks to prove multi-chunk 60-min processing completes cleanly
        az60 = client.post(f"/api/videos/{vid60_id}/analyze", json={"chunk_seconds": 1800, "include_vision": False})
        assert az60.status_code == 200
        # Duplicate-job guard: re-triggering analyze while queued/running returns the active job
        az60_dup = client.post(f"/api/videos/{vid60_id}/analyze", json={"chunk_seconds": 1800, "include_vision": False})
        assert az60_dup.status_code == 200
        assert az60_dup.json()["job"]["id"] == az60.json()["job"]["id"]
        job60 = _wait_for_job(client, az60.json()["job"]["id"], timeout_s=240)
        assert job60["status"] == "completed", f"60-min job failed: {job60}"

        transcript = client.get(f"/api/videos/{vid60_id}").json()["transcript"]
        assert transcript["engine_used"] == "faster-whisper" and transcript["chunk_count"] == 2

        # 4. Upload spoken multi-scene video & run full AI Video Analysis
        with open(spoken_mp4, "rb") as vf:
            up_r = client.post("/api/videos/upload", files={"files": ("spoken_demo.mp4", vf, "video/mp4")}, data={"auto_analyze": "true"})
        assert up_r.status_code == 200
        vid_id = up_r.json()["uploaded"][0]["video"]["id"]
        assert not up_r.json()["uploaded"][0]["video"]["rights_verified"]
        az_job_id = up_r.json()["uploaded"][0]["job"]["id"]
        az_job = _wait_for_job(client, az_job_id, timeout_s=240)
        assert az_job["status"] == "completed", f"Spoken analysis failed: {az_job}"

        detail = client.get(f"/api/videos/{vid_id}").json()
        assert detail["transcript"]["engine_used"] == "faster-whisper"
        assert any(s["words"] for s in detail["transcript"]["segments"])
        assert len(detail["video"]["speakers"]) >= 1
        assert len(detail["video"]["timeline"]) >= 1
        assert len(detail["scenes"]) >= 1
        assert len(detail["highlights"]) >= 1
        hl0 = detail["highlights"][0]
        for key in [
            "start_time", "end_time", "transcript", "category", "ai_score",
            "reason", "suggested_title", "suggested_editing_style", "criteria_scores", "narrative_breakdown",
        ]:
            assert key in hl0
        assert len(hl0["criteria_scores"]) == 7

        # 5. Generate 3 distinct Shorts + Shot Plan + Quality Review + Animated Subtitles + Thumbnails + Metadata
        sh_r = client.post(f"/api/videos/{vid_id}/shorts/generate", json={"count": 3})
        assert sh_r.status_code == 200
        sh_job = _wait_for_job(client, sh_r.json()["job"]["id"], timeout_s=240)
        assert sh_job["status"] == "completed", f"Shorts generation failed: {sh_job}"

        clips = client.get(f"/api/clips?video_id={vid_id}").json()
        assert len(clips) == 3
        purposes = {c["purpose"] for c in clips}
        assert len(purposes) == 3  # 3 distinct purposes/clips

        for c in clips:
            assert 19.0 <= c["duration"] <= 120.5
            assert len(c["shot_plan"]) >= 1
            assert c["quality_report"].get("passed") is True
            assert len(c["subtitle_cues"]) >= 1
            assert Path(c["edited_clip_path"]).exists()
            assert Path(c["subtitle_ass_path"]).exists()
            assert Path(c["subtitle_srt_path"]).exists()
            assert Path(c["thumbnail_path"]).exists()
            assert Path(c["export_path"]).exists()
            assert len(c["title_alternatives"]) == 3
            assert len(c["hashtags"]) >= 3
            # Preview & export endpoints
            assert client.get(c["preview_url"]).status_code == 200
            assert client.get(c["thumbnail_url"]).status_code == 200
            assert client.get(f"/api/clips/{c['id']}/export").status_code == 200

        # 6. Long-form Studio workflow
        lf_r = client.post(f"/api/videos/{vid_id}/longform/generate", json={"target_bracket": "7-10", "include_subtitles": True, "include_music": True})
        assert lf_r.status_code == 200
        lf_job = _wait_for_job(client, lf_r.json()["job"]["id"], timeout_s=240)
        assert lf_job["status"] == "completed", f"Longform failed: {lf_job}"

        lfs = client.get("/api/longform").json()
        lf0 = next(p for p in lfs if p["id"] == lf_r.json()["project_id"])
        assert lf0["status"] == "ready"
        assert len(lf0["title_alternatives"]) == 3
        assert len(lf0["chapters"]) >= 2
        assert lf0["pinned_comment"]
        assert client.get(f"/api/longform/{lf0['id']}/export").status_code == 200

        # 7. YouTube Comment Timestamp Extraction + Rights Gate unit verification
        m = TIMESTAMP_RE.search("Clip this at 12:45 — best moment!")
        assert m and parse_timestamp_seconds(m) == 765
        assert _score_comment_sentiment("This part is fire and hilarious!") > 0

        # Unauthorized Standard YouTube URL without permission confirmation must be rejected (403)
        yt_block = client.post(
            "/api/videos/youtube/import",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "confirm_reuse_permission": False},
        )
        # Either 403 (rights blocked) or 400 (if offline) — never silently accepted!
        assert yt_block.status_code == 403

        # 8. Discovery, Accounts, Approval-based Publishing, Duplicate Prevention & 12h Expiration
        disc = client.get("/api/discovery").json()
        assert len(disc) >= 3

        accts = client.get("/api/accounts").json()
        assert len(accts["accounts"]) == 4

        # Queue Short #1 to Snapchat (export-ready workflow) and YouTube (pending approval)
        q_snap = client.post("/api/publishing/queue", json={"clip_id": clips[0]["id"], "platforms": ["snapchat", "youtube"]})
        assert q_snap.status_code == 200
        pub_items = q_snap.json()["queued"]
        assert len(pub_items) == 2

        yt_pub = next(p for p in pub_items if p["platform"] == "youtube")
        assert client.post(f"/api/publishing/queue/{yt_pub['id']}/approve").status_code == 403
        assert client.post(f"/api/publishing/queue/{yt_pub['id']}/cancel").status_code == 200
        assert client.post(f"/api/publishing/queue/{yt_pub['id']}/retry").status_code == 403
        # Duplicate prevention check
        dup = client.post("/api/publishing/queue", json={"clip_id": clips[0]["id"], "platforms": ["snapchat"]})
        assert dup.status_code == 409

        # Authorize 12-hour session & approve Snapchat export-ready publish
        auth_r = client.post("/api/publishing/authorize", json={"mode": "approval", "confirmed_by_user": True})
        assert auth_r.status_code == 200
        assert auth_r.json()["is_authorized"] is True

        snap_pub = next(p for p in pub_items if p["platform"] == "snapchat")
        app_r = client.post(f"/api/publishing/queue/{snap_pub['id']}/approve")
        assert app_r.status_code == 200
        pub_job = _wait_for_job(client, app_r.json()["job"]["id"], timeout_s=30)
        assert pub_job["status"] == "completed"
        exported = next(q for q in client.get("/api/publishing/queue").json() if q["id"] == snap_pub["id"])
        assert exported["status"] == "export_ready"
        assert (Path(exported["export_bundle_path"]) / "spotlight_video.mp4").is_file()

        # Test 12-hour authorization expiration enforcement
        expired_iso = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        with db_session() as conn:
            conn.execute("UPDATE publishing_authorization SET expires_at = ? WHERE id = 1", (expired_iso,))
        st_exp = get_publishing_auth_status()
        assert st_exp["is_authorized"] is False
        assert st_exp["expired"] is True
        allowed, _ = can_execute_publish(is_manual_trigger=True)
        assert allowed is False

        # Test Global Pause & Emergency Stop
        assert client.post("/api/system/pause?paused=true").json()["global_paused"] is True
        assert client.post("/api/system/pause?paused=false").json()["global_paused"] is False
        assert client.post("/api/system/emergency-stop").json()["authorization"]["emergency_stopped"] is True

        # 9. Analytics & Learning Feedback Loop
        rec = client.post(
            "/api/analytics/record",
            json={
                "platform": "youtube",
                "content_id": clips[0]["id"],
                "views": 1200,
                "likes": 140,
                "comments": 18,
                "shares": 24,
                "editing_style": clips[0]["editing_style"],
                "subtitle_preset": clips[0]["subtitle_preset"],
                "hook_type": "question_hook",
                "duration_sec": clips[0]["duration"],
                "topic_category": "educational_moment",
            },
        )
        assert rec.status_code == 200
        ana = client.get("/api/analytics").json()
        assert ana["total_records"] >= 1
        assert len(ana["learning_insights"]) >= 1

        if os.getenv("CLIPPER_TEST_PG_BIN"):
            _check_frozen_import(request.getfixturevalue("runtime"), tmp_path, dirs["root"], clips, lf0)

        # Clean up test videos from DB/storage
        client.delete(f"/api/videos/{vid60_id}")
        client.delete(f"/api/videos/{vid_id}")


def _check_frozen_import(engine, tmp_path, root, clips, longform):
    """Exercise the actual editor layout and checkpoint a copy while the test client is idle."""
    import sqlite3
    from contextlib import closing
    from uuid import uuid4

    from sqlalchemy import text
    from backend.tenant.database import workspace_transaction
    from backend.tenant.snapshot import verify_library

    wid = uuid4()
    with workspace_transaction(engine, wid) as conn:
        conn.execute(text("INSERT INTO workspaces(id,name) VALUES (:w,'editor fixture')"), {"w": wid})
    frozen = tmp_path / "backup.db"
    with db_session() as db, closing(sqlite3.connect(frozen)) as copy:
        db.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
    stage = tmp_path / "private-stage"
    report = verify_library(engine, wid, frozen, root, stage, "Asia/Kolkata")
    assert report["missing_assets"] == []
    assert len(report["mapping"]["legacy_sources"]) == 2
    assert set(report["mapping"]["legacy_projects"]) == {
        "longform:" + longform["id"], *("short:" + c["id"] for c in clips)
    }
    assert len(report["unassigned_history"]) == 2
    assert len(report["mapping"]["legacy_publication_projects"]) == 2
    assert (stage / report["manifest_key"]).is_file()
