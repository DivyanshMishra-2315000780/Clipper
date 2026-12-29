"""ClipForge AI FastAPI Application & REST API."""

from __future__ import annotations

import json
import mimetypes
import uuid
from html import escape
from fastapi import Request
from threading import Lock
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiofiles
from starlette.concurrency import run_in_threadpool
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import (
    SECRET_ENV_KEYS,
    get_masked_env_status,
    settings,
    update_env_values,
)
from backend.database import (
    db_session,
    get_all_app_settings,
    get_app_setting,
    init_db,
    log_activity,
    set_app_setting,
    utc_now_iso,
)
from backend.models import (
    AnalyzeRequest,
    AuthorizePublishingRequest,
    ChunkedUploadInitRequest,
    DiscoveryFeedbackRequest,
    DiscoveryRefreshRequest,
    GenerateLongformRequest,
    GenerateShortsRequest,
    QueuePublishRequest,
    RecordAnalyticsRequest,
    RegenerateClipRequest,
    SettingsUpdateRequest,
    UpdateClipRequest,
    YouTubeImportRequest,
)
from backend.services.analytics_engine import (
    get_analytics_summary,
    record_analytics_metric,
    sync_youtube_published_metrics,
)
from backend.services import composition, cutting_room
from backend import resources
from backend.services.discovery_engine import list_recommendations, refresh_recommendations
from backend.services.editing_engine import EDITING_STYLES
from backend.services.longform_engine import generate_longform_job
from backend.services.publishing_manager import (
    can_execute_publish,
    authorize_publishing_session,
    emergency_stop_publishing,
    get_publishing_auth_status,
    pause_publishing_session,
)
from backend.services.shorts_engine import generate_shorts_cycle_job, regenerate_single_clip_job
from backend.services.social_oauth import (
    build_oauth_authorize_url,
    disconnect_social_account,
    enqueue_publish_item,
    get_oauth_config_status,
    handle_oauth_callback,
    publish_item_job,
)
from backend.services.subtitle_engine import SUBTITLE_PRESETS
from backend.services.video_analysis import analyze_video_pipeline
from backend.services.worker_queue import worker_queue
from backend.services.youtube_intel import (
    check_youtube_source_and_intel,
    download_authorized_youtube_video,
    save_youtube_intel,
)
from backend.utils.ffmpeg_helper import get_ffmpeg_bins, probe_video

SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv"}


def _youtube_import_job(
    job_id: str,
    video_id: str,
    payload: Dict[str, Any],
    progress_cb: Any,
) -> Dict[str, Any]:
    if not settings.allow_youtube_downloads:
        raise ValueError("YouTube downloads are disabled. Upload an authorized master.")
    url = payload["url"]
    dirs = settings.ensure_directories()
    try:
        progress_cb(5.0, "Downloading authorized YouTube video...")
        dl_path = download_authorized_youtube_video(url, dirs["originals"], video_id, progress_cb=progress_cb)
        info = probe_video(dl_path)
        with db_session() as conn:
            conn.execute(
                """
                UPDATE videos
                SET file_path = ?, filename = ?, duration_seconds = ?, width = ?, height = ?,
                    fps = ?, file_size_bytes = ?, format = ?, status = 'uploaded', error_message = NULL, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(dl_path),
                    dl_path.name,
                    info["duration_seconds"],
                    info["width"],
                    info["height"],
                    info["fps"],
                    info["file_size_bytes"],
                    info["format"],
                    utc_now_iso(),
                    video_id,
                ),
            )
        if payload.get("auto_analyze", True):
            analyze_video_pipeline(job_id, video_id, payload, progress_cb)
        return {"video_id": video_id, "file_path": str(dl_path)}
    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                "UPDATE videos SET status = 'failed', error_message = ?, updated_at = ? WHERE id = ?",
                (str(exc), utc_now_iso(), video_id),
            )
        raise


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_directories()
    init_db()
    composition.initialize()
    cutting_room.initialize()
    resources.configure(resources.Mode.model_validate(get_app_setting("media_budget", {})))
    worker_queue.register_handler("render_composition", composition.render_job)
    worker_queue.register_handler("analyze_video", analyze_video_pipeline)
    worker_queue.register_handler("youtube_import", _youtube_import_job)
    worker_queue.register_handler("generate_shorts", generate_shorts_cycle_job)
    worker_queue.register_handler("regenerate_clip", regenerate_single_clip_job)
    worker_queue.register_handler("generate_longform", generate_longform_job)
    worker_queue.register_handler("publish_item", publish_item_job)
    max_w = int(get_app_setting("max_workers", settings.max_workers))
    worker_queue.start(num_workers=max_w)
    log_activity("info", "system", "ClipForge AI backend started")
    yield
    worker_queue.stop()


app = FastAPI(title="ClipForge AI API", version="1.0.0", lifespan=lifespan)
app.include_router(composition.router)
app.include_router(cutting_room.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# System, Dashboard & Global Controls
# ---------------------------------------------------------------------------
@app.middleware("http")
async def local_boundary(request: Request, call_next):
    # This application owns a single local library. The hosted API has separate middleware.
    origin = request.headers.get("origin")
    local = request.url.hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
    if not local or (request.method != "OPTIONS" and origin and origin != str(request.base_url).rstrip("/")
                     and origin not in settings.cors_origin_list):
        return JSONResponse({"detail": "Use the local studio origin"}, status_code=403)
    return await call_next(request)


@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    ffmpeg_ok = False
    try:
        f_bin, p_bin = get_ffmpeg_bins()
        ffmpeg_ok = bool(f_bin)
    except Exception:
        f_bin, p_bin = "", None
    return {
        "status": "ok",
        "app": settings.app_name,
        "ffmpeg_available": ffmpeg_ok,
        "ffprobe_available": bool(p_bin),
        "paused": worker_queue.is_paused(),
        "time": utc_now_iso(),
    }


@app.get("/api/system/resources")
def local_resources() -> Dict[str, Any]:
    from backend.local_monitor import sample

    return sample(settings.storage_dir)


@app.get("/api/system/media-budget")
def media_budget():
    config = resources.current()
    return {"settings": config, "effective": resources.admission(config).effective(), "cpus": resources.CPUS}


@app.put("/api/system/media-budget")
def update_media_budget(policy: resources.Mode):
    set_app_setting("media_budget", policy.model_dump())
    resources.configure(policy)
    return media_budget()


@app.get("/api/dashboard")
def get_dashboard() -> Dict[str, Any]:
    with db_session() as conn:
        total_videos = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
        analyzed_videos = conn.execute("SELECT COUNT(*) FROM videos WHERE status = 'analyzed'").fetchone()[0]
        shorts_generated = conn.execute("SELECT COUNT(*) FROM clips WHERE status != 'rejected'").fetchone()[0]
        longform_generated = conn.execute("SELECT COUNT(*) FROM longform_projects WHERE status = 'ready'").fetchone()[0]
        published_videos = conn.execute("SELECT COUNT(*) FROM publish_queue WHERE status = 'published'").fetchone()[0]
        pending_pub = conn.execute(
            "SELECT COUNT(*) FROM publish_queue WHERE status IN ('pending_approval', 'approved', 'scheduled', 'export_ready')"
        ).fetchone()[0]
        processing_jobs = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN ('queued', 'running')"
        ).fetchone()[0]
        recent_activity = [
            dict(r)
            for r in conn.execute("SELECT * FROM activity_logs ORDER BY id DESC LIMIT 20").fetchall()
        ]
        recent_jobs = [
            dict(r)
            for r in conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 12").fetchall()
        ]

    analytics = get_analytics_summary()
    auth_status = get_publishing_auth_status()

    return {
        "stats": {
            "total_videos_processed": analyzed_videos,
            "total_videos_uploaded": total_videos,
            "shorts_generated": shorts_generated,
            "longform_generated": longform_generated,
            "published_videos": published_videos,
            "pending_publishing_jobs": pending_pub,
            "processing_jobs": processing_jobs,
            "daily_publishing_target": get_app_setting("daily_shorts_target", 3),
        },
        "global_paused": worker_queue.is_paused(),
        "authorization": auth_status,
        "platform_performance": analytics["platform_breakdown"],
        "recent_activity": recent_activity,
        "recent_jobs": recent_jobs,
    }


@app.post("/api/system/pause")
def toggle_pause(paused: Optional[bool] = None) -> Dict[str, Any]:
    new_state = (not worker_queue.is_paused()) if paused is None else bool(paused)
    worker_queue.set_paused(new_state)
    return {"global_paused": new_state}


@app.post("/api/system/emergency-stop")
def trigger_emergency_stop() -> Dict[str, Any]:
    auth = emergency_stop_publishing()
    return {"status": "emergency_stopped", "authorization": auth}


# ---------------------------------------------------------------------------
# Media File Streaming / Downloads
# ---------------------------------------------------------------------------
@app.get("/api/media/{folder}/{filename}")
def serve_media(folder: str, filename: str):
    dirs = settings.ensure_directories()
    if folder not in {"clips", "longform", "thumbnails", "originals", "exports", "subtitles", "audio"}:
        raise HTTPException(status_code=404, detail="Unknown media folder")
    if Path(filename).name != filename or ":" in filename or filename.startswith("."):
        raise HTTPException(status_code=404, detail="Unknown media folder")
    base = dirs[folder].resolve()
    target = (base / filename).resolve()
    if target.parent != base or not target.is_file() or target.name != filename:
        raise HTTPException(status_code=404, detail="File not found")
    mime, _ = mimetypes.guess_type(str(target))
    return FileResponse(path=str(target), media_type=mime or "application/octet-stream", filename=target.name)


@app.get("/api/clips/{clip_id}/export")
def download_clip_export(clip_id: str):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Clip not found")
    p = Path(row["export_path"] or row["edited_clip_path"] or "")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Exported file missing")
    return FileResponse(path=str(p), media_type="video/mp4", filename=f"{clip_id}.mp4")


# ---------------------------------------------------------------------------
# Video Upload (Standard, Multi-file, Chunked Resumable) & YouTube URL
# ---------------------------------------------------------------------------
@app.get("/api/videos")
def list_videos() -> List[Dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM videos ORDER BY created_at DESC").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["rights_details"] = json.loads(d.pop("rights_details_json", "{}") or "{}")
            d["speakers"] = json.loads(d.pop("speakers_json", "[]") or "[]")
            d.pop("timeline_json", None)
            result.append(d)
        return result


@app.get("/api/videos/{video_id}")
def get_video_detail(video_id: str) -> Dict[str, Any]:
    with db_session() as conn:
        v = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not v:
            raise HTTPException(status_code=404, detail="Video not found")
        t = conn.execute("SELECT * FROM transcripts WHERE video_id = ?", (video_id,)).fetchone()
        scenes = conn.execute("SELECT * FROM scenes WHERE video_id = ? ORDER BY scene_index ASC", (video_id,)).fetchall()
        highlights = conn.execute("SELECT * FROM highlights WHERE video_id = ? ORDER BY hard_rejected ASC, ai_score DESC", (video_id,)).fetchall()
        yt = conn.execute("SELECT * FROM youtube_intel WHERE video_id = ?", (video_id,)).fetchone()

    video_d = dict(v)
    video_d["rights_details"] = json.loads(video_d.pop("rights_details_json", "{}") or "{}")
    video_d["speakers"] = json.loads(video_d.pop("speakers_json", "[]") or "[]")
    video_d["timeline"] = json.loads(video_d.pop("timeline_json", "[]") or "[]")
    transcript_d = None
    if t:
        transcript_d = dict(t)
        transcript_d["segments"] = json.loads(transcript_d.pop("segments_json", "[]") or "[]")
    yt_d = None
    if yt:
        yt_d = dict(yt)
        yt_d["heatmap"] = json.loads(yt_d.pop("heatmap_json", "[]") or "[]")
        yt_d["comments"] = json.loads(yt_d.pop("comments_json", "[]") or "[]")
        yt_d["extracted_timestamps"] = json.loads(yt_d.pop("extracted_timestamps_json", "[]") or "[]")

    scenes_out = []
    for s in scenes:
        sd = dict(s)
        sd["face_boxes"] = json.loads(sd.pop("face_boxes_json", "[]") or "[]")
        sd["object_boxes"] = json.loads(sd.pop("object_boxes_json", "[]") or "[]")
        scenes_out.append(sd)

    hl_out = []
    for h in highlights:
        hd = dict(h)
        hd["criteria_scores"] = json.loads(hd.pop("criteria_scores_json", "{}") or "{}")
        hd["narrative_breakdown"] = json.loads(hd.pop("narrative_breakdown_json", "{}") or "{}")
        hd["weaknesses"] = json.loads(hd.pop("weaknesses_json", "[]") or "[]")
        hd["recommended_improvements"] = json.loads(hd.pop("improvements_json", "[]") or "[]")
        hl_out.append(hd)

    return {
        "video": video_d,
        "transcript": transcript_d,
        "scenes": scenes_out,
        "highlights": hl_out,
        "youtube_intel": yt_d,
    }


def _probe_upload(path: Path) -> Dict[str, Any]:
    info = probe_video(path)
    if not all(info[key] > 0 for key in ("width", "height", "duration_seconds")):
        raise ValueError("A video stream with positive duration is required")
    return info


@app.post("/api/videos/upload")
async def upload_videos(
    files: List[UploadFile] = File(...),
    auto_analyze: bool = Form(True),
) -> Dict[str, Any]:
    dirs = settings.ensure_directories()
    uploaded: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []

    for f in files:
        orig_name = Path(f.filename or "video.mp4").name
        ext = Path(orig_name).suffix.lower()
        if ext not in SUPPORTED_VIDEO_EXTS:
            errors.append({"filename": orig_name, "error": f"Unsupported format '{ext}'"})
            continue

        video_id = f"vid_{uuid.uuid4().hex[:12]}"
        dest_path = dirs["originals"] / f"{video_id}{ext}"
        async with aiofiles.open(dest_path, "wb") as out:
            while chunk := await f.read(1024 * 1024):
                await out.write(chunk)

        try:
            info = _probe_upload(dest_path)
        except Exception as exc:
            dest_path.unlink(missing_ok=True)
            errors.append({"filename": orig_name, "error": f"Invalid video file: {exc}"})
            continue

        now = utc_now_iso()
        title = Path(orig_name).stem.replace("_", " ").replace("-", " ").strip() or orig_name
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO videos (
                    id, title, filename, file_path, source_type, rights_verified,
                    rights_details_json, duration_seconds, width, height, fps,
                    file_size_bytes, format, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'upload', 0, ?, ?, ?, ?, ?, ?, ?, 'uploaded', ?, ?)
                """,
                (
                    video_id,
                    title,
                    orig_name,
                    str(dest_path),
                    json.dumps({"reason": "Local user upload"}),
                    info["duration_seconds"],
                    info["width"],
                    info["height"],
                    info["fps"],
                    info["file_size_bytes"],
                    info["format"],
                    now,
                    now,
                ),
            )
            row = dict(conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone())

        job = None
        if auto_analyze:
            job = worker_queue.enqueue("analyze_video", video_id, {"include_vision": True})
        uploaded.append({"video": row, "job": job})

    if not uploaded and errors:
        raise HTTPException(status_code=400, detail=errors)
    return {"uploaded": uploaded, "errors": errors}


@app.post("/api/videos/upload/chunked/init")
def init_chunked_upload(req: ChunkedUploadInitRequest) -> Dict[str, Any]:
    ext = Path(req.filename).suffix.lower()
    if ext not in SUPPORTED_VIDEO_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported video format: {ext}")
    dirs = settings.ensure_directories()
    upload_id = f"up_{uuid.uuid4().hex[:12]}"
    total_chunks = max(1, (req.total_size + req.chunk_size - 1) // req.chunk_size)
    temp_path = dirs["chunks"] / f"{upload_id}{ext}.part"
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO upload_sessions (upload_id, filename, total_size, chunk_size, total_chunks, received_chunks_json, temp_path, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, '[]', ?, 'in_progress', ?, ?)
            """,
            (upload_id, req.filename, req.total_size, req.chunk_size, total_chunks, str(temp_path), now, now),
        )
    return {"upload_id": upload_id, "total_chunks": total_chunks, "chunk_size": req.chunk_size}


@app.get("/api/videos/upload/chunked/{upload_id}/status")
def get_chunked_upload_status(upload_id: str) -> Dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM upload_sessions WHERE upload_id = ?", (upload_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Upload session not found")
    d = dict(row)
    d["received_chunks"] = json.loads(d.pop("received_chunks_json", "[]"))
    return d


# Local mode runs in one process. Bound lock memory while serializing writes
# and finalization for the same session without blocking unrelated probes.
_upload_locks = [Lock() for _ in range(64)]


def _open_upload(upload_id: str):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM upload_sessions WHERE upload_id = ?", (upload_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Upload session not found")
    if row["status"] != "in_progress":
        raise HTTPException(409, "Upload session is closed")
    return row


@app.post("/api/videos/upload/chunked/{upload_id}/chunk")
async def upload_chunk(
    upload_id: str,
    chunk_index: int = Form(...),
    chunk: UploadFile = File(...),
) -> Dict[str, Any]:
    row = await run_in_threadpool(_open_upload, upload_id)
    if not 0 <= chunk_index < row["total_chunks"]:
        raise HTTPException(422, "Invalid chunk index")
    offset = chunk_index * row["chunk_size"]
    expected = min(row["chunk_size"], row["total_size"] - offset)
    data = await chunk.read(expected + 1)
    if len(data) != expected:
        raise HTTPException(422, "Chunk length does not match upload declaration")
    return await run_in_threadpool(_write_chunk, upload_id, chunk_index, data)


def _write_chunk(upload_id: str, index: int, data: bytes) -> Dict[str, Any]:
    with _upload_locks[hash(upload_id) % len(_upload_locks)]:
        row = _open_upload(upload_id)
        path = Path(row["temp_path"])
        received = set(json.loads(row["received_chunks_json"] or "[]")) if path.exists() else set()
        with path.open("r+b" if path.exists() else "wb") as stream:
            stream.seek(index * row["chunk_size"])
            stream.write(data)
        received.add(index)
        indexes = sorted(received)
        with db_session() as conn:
            conn.execute(
                "UPDATE upload_sessions SET received_chunks_json = ?, updated_at = ? WHERE upload_id = ?",
                (json.dumps(indexes), utc_now_iso(), upload_id),
            )
        return {"upload_id": upload_id, "received_chunks": indexes, "total_chunks": row["total_chunks"]}


@app.post("/api/videos/upload/chunked/{upload_id}/complete")
def complete_chunked_upload(upload_id: str, auto_analyze: bool = True) -> Dict[str, Any]:
    with _upload_locks[hash(upload_id) % len(_upload_locks)]:
        return _finish_upload(upload_id, auto_analyze)


def _finish_upload(upload_id: str, auto_analyze: bool) -> Dict[str, Any]:
    row = _open_upload(upload_id)
    temp_path = Path(row["temp_path"])
    received = json.loads(row["received_chunks_json"] or "[]")
    if (len(received) != row["total_chunks"] or any(i != v for i, v in enumerate(received))
            or not temp_path.is_file() or temp_path.stat().st_size != row["total_size"]):
        raise HTTPException(409, "Upload incomplete. Resume missing chunks before completing.")
    try:
        info = _probe_upload(temp_path)
    except ValueError as exc:
        raise HTTPException(422, "Invalid video stream. Replace the file and retry.") from exc

    ext = Path(row["filename"]).suffix.lower()
    dirs = settings.ensure_directories()
    video_id = f"vid_{uuid.uuid4().hex[:12]}"
    dest_path = dirs["originals"] / f"{video_id}{ext}"
    now = utc_now_iso()
    title = Path(row["filename"]).stem.replace("_", " ").strip()
    temp_path.rename(dest_path)
    try:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO videos (
                    id, title, filename, file_path, source_type, rights_verified, rights_details_json,
                    duration_seconds, width, height, fps, file_size_bytes, format, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'upload', 0, ?, ?, ?, ?, ?, ?, ?, 'uploaded', ?, ?)
                """,
                (
                    video_id,
                    title,
                    row["filename"],
                    str(dest_path),
                    json.dumps({"reason": "Chunked resumable upload"}),
                    info["duration_seconds"],
                    info["width"],
                    info["height"],
                    info["fps"],
                    info["file_size_bytes"],
                    info["format"],
                    now,
                    now,
                ),
            )
            conn.execute("UPDATE upload_sessions SET status = 'completed', updated_at = ? WHERE upload_id = ?", (now, upload_id))
            v_row = dict(conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone())

    except Exception:
        dest_path.rename(temp_path)
        raise

    job = worker_queue.enqueue("analyze_video", video_id, {"include_vision": True}) if auto_analyze else None
    return {"video": v_row, "job": job}


@app.post("/api/videos/youtube/check")
def check_youtube_url(req: YouTubeImportRequest) -> Dict[str, Any]:
    try:
        meta = check_youtube_source_and_intel(req.url, confirm_reuse_permission=req.confirm_reuse_permission)
        return {**meta, "downloads_enabled": settings.allow_youtube_downloads}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/videos/youtube/import")
def import_youtube_url(req: YouTubeImportRequest) -> Dict[str, Any]:
    if not settings.allow_youtube_downloads:
        raise HTTPException(403, "YouTube downloads are disabled. Upload an authorized master.")
    try:
        meta = check_youtube_source_and_intel(req.url, confirm_reuse_permission=req.confirm_reuse_permission)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if not req.confirm_reuse_permission or not meta["reuse_permitted"]:
        raise HTTPException(
            status_code=403,
            detail={
                "message": meta["rights_reason"],
                "license_status": meta["license_status"],
                "youtube_intel": meta,
            },
        )

    video_id = f"vid_{uuid.uuid4().hex[:12]}"
    now = utc_now_iso()
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO videos (
                id, title, filename, file_path, source_type, source_url, rights_verified,
                rights_details_json, duration_seconds, status, created_at, updated_at
            ) VALUES (?, ?, ?, '', 'youtube', ?, 0, ?, ?, 'downloading', ?, ?)
            """,
            (
                video_id,
                meta["title"] or f"YouTube {meta['youtube_id']}",
                f"{video_id}.mp4",
                req.url,
                json.dumps({"license_status": meta["license_status"], "reason": meta["rights_reason"]}),
                meta.get("duration_seconds") or 0,
                now,
                now,
            ),
        )
        v_row = dict(conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone())

    save_youtube_intel(video_id, meta)
    job = worker_queue.enqueue(
        "youtube_import",
        video_id,
        {"url": req.url, "auto_analyze": req.auto_analyze, "include_vision": True},
    )
    return {"video": v_row, "youtube_intel": meta, "job": job}


@app.post("/api/videos/{video_id}/analyze")
def trigger_analyze(video_id: str, req: AnalyzeRequest = AnalyzeRequest()) -> Dict[str, Any]:
    with db_session() as conn:
        v = conn.execute("SELECT id, status, file_path FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not v:
        raise HTTPException(status_code=404, detail="Video not found")
    if not v["file_path"] or not Path(v["file_path"]).is_file():
        raise HTTPException(status_code=400, detail=f"Video is '{v['status']}' and local file is not ready yet.")
    job = worker_queue.enqueue("analyze_video", video_id, req.model_dump())
    return {"job": job}


@app.delete("/api/videos/{video_id}")
def delete_video(video_id: str) -> Dict[str, Any]:
    with db_session() as conn:
        v = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not v:
            raise HTTPException(status_code=404, detail="Video not found")
        clips = conn.execute("SELECT * FROM clips WHERE video_id = ?", (video_id,)).fetchall()
        lfs = conn.execute("SELECT * FROM longform_projects WHERE video_id = ?", (video_id,)).fetchall()
        conn.execute("DELETE FROM videos WHERE id = ?", (video_id,))

    for p_str in [v["file_path"], v["audio_path"]]:
        if p_str:
            Path(p_str).unlink(missing_ok=True)
    dirs = settings.ensure_directories()
    for orphan in dirs["originals"].glob(f"{video_id}.*"):
        orphan.unlink(missing_ok=True)
    for orphan in dirs["audio"].glob(f"{video_id}.*"):
        orphan.unlink(missing_ok=True)
    for c in clips:
        for k in ["raw_clip_path", "edited_clip_path", "subtitle_ass_path", "subtitle_srt_path", "thumbnail_path", "export_path"]:
            if c[k]:
                Path(c[k]).unlink(missing_ok=True)
    for lf in lfs:
        for k in ["output_path", "thumbnail_path", "subtitle_path", "export_path"]:
            if lf[k]:
                Path(lf[k]).unlink(missing_ok=True)

    log_activity("info", "videos", f"Deleted video {video_id} and associated artifacts")
    return {"deleted": video_id}


# ---------------------------------------------------------------------------
# Background Jobs (View, Cancel, Retry)
# ---------------------------------------------------------------------------
@app.get("/api/jobs")
def list_jobs() -> List[Dict[str, Any]]:
    with db_session() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 100").fetchall()]


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> Dict[str, Any]:
    ok = worker_queue.cancel_job(job_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Job could not be cancelled (already finished or not found)")
    return {"cancelled": job_id}


@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: str) -> Dict[str, Any]:
    ok = worker_queue.retry_job(job_id)
    if not ok:
        raise HTTPException(status_code=400, detail="Job could not be retried")
    return {"retried": job_id}


# ---------------------------------------------------------------------------
# Shorts Studio
# ---------------------------------------------------------------------------
@app.get("/api/presets")
def list_presets() -> Dict[str, Any]:
    return {"editing_styles": EDITING_STYLES, "subtitle_presets": SUBTITLE_PRESETS}


@app.post("/api/videos/{video_id}/shorts/generate")
def generate_shorts(video_id: str, req: GenerateShortsRequest = GenerateShortsRequest()) -> Dict[str, Any]:
    with db_session() as conn:
        v = conn.execute("SELECT id, status, file_path FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not v:
        raise HTTPException(status_code=404, detail="Video not found")
    if not v["file_path"] or not Path(v["file_path"]).is_file():
        raise HTTPException(status_code=400, detail=f"Source video is currently '{v['status']}'. Wait for download/upload to complete.")
    if v["status"] != "analyzed":
        raise HTTPException(status_code=400, detail="Video must be analyzed before generating Shorts.")
    job = worker_queue.enqueue("generate_shorts", video_id, req.model_dump())
    return {"job": job}


@app.get("/api/clips")
def list_clips(video_id: Optional[str] = None) -> List[Dict[str, Any]]:
    with db_session() as conn:
        if video_id:
            rows = conn.execute(
                "SELECT * FROM clips WHERE video_id = ? ORDER BY created_at DESC, clip_index ASC", (video_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM clips ORDER BY created_at DESC, clip_index ASC").fetchall()

    res = []
    for r in rows:
        d = dict(r)
        for jf, key, default_s in [
            ("title_alternatives_json", "title_alternatives", "[]"),
            ("hashtags_json", "hashtags", "[]"),
            ("keywords_json", "keywords", "[]"),
            ("platform_metadata_json", "platform_metadata", "{}"),
            ("subtitle_config_json", "subtitle_config", "{}"),
            ("shot_plan_json", "shot_plan", "[]"),
            ("quality_report_json", "quality_report", "{}"),
            ("narrative_breakdown_json", "narrative_breakdown", "{}"),
            ("criteria_scores_json", "criteria_scores", "{}"),
            ("subtitle_cues_json", "subtitle_cues", "[]"),
        ]:
            d[key] = json.loads(d.pop(jf, default_s) or default_s)
        d["preview_url"] = f"/api/media/clips/{Path(d['edited_clip_path']).name}" if d.get("edited_clip_path") else None
        d["thumbnail_url"] = f"/api/media/thumbnails/{Path(d['thumbnail_path']).name}" if d.get("thumbnail_path") else None
        res.append(d)
    return res


@app.patch("/api/clips/{clip_id}")
def update_clip(clip_id: str, req: UpdateClipRequest) -> Dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Clip not found")
        updates = {}
        if req.title is not None:
            updates["title"] = req.title
        if req.caption is not None:
            updates["caption"] = req.caption
        if req.description is not None:
            updates["description"] = req.description
        if req.hashtags is not None:
            updates["hashtags_json"] = json.dumps(req.hashtags)
        if req.keywords is not None:
            updates["keywords_json"] = json.dumps(req.keywords)
        if req.cover_text is not None:
            updates["cover_text"] = req.cover_text
        if req.language is not None:
            updates["language"] = req.language
        if req.subtitle_config is not None:
            updates["subtitle_config_json"] = json.dumps(req.subtitle_config)
        if req.subtitle_cues is not None:
            updates["subtitle_cues_json"] = json.dumps(req.subtitle_cues, ensure_ascii=False)
        if updates:
            updates["updated_at"] = utc_now_iso()
            set_clause = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE clips SET {set_clause} WHERE id = ?", (*updates.values(), clip_id))

    # Re-render if trim, style, preset, subtitle_config, or subtitle_cues changed
    needs_render = any(
        x is not None
        for x in (
            req.start_time,
            req.end_time,
            req.editing_style,
            req.subtitle_preset,
            req.subtitle_config,
            req.subtitle_cues,
        )
    )
    job = None
    if needs_render:
        job = worker_queue.enqueue(
            "regenerate_clip",
            clip_id,
            {
                "start_time": req.start_time,
                "end_time": req.end_time,
                "editing_style": req.editing_style,
                "subtitle_preset": req.subtitle_preset,
                "subtitle_config": req.subtitle_config,
                "subtitle_cues": req.subtitle_cues,
            },
        )
    return {"updated": clip_id, "job": job}


@app.post("/api/clips/{clip_id}/regenerate")
def regenerate_clip(clip_id: str, req: RegenerateClipRequest = RegenerateClipRequest()) -> Dict[str, Any]:
    with db_session() as conn:
        c = conn.execute("SELECT id FROM clips WHERE id = ?", (clip_id,)).fetchone()
    if not c:
        raise HTTPException(status_code=404, detail="Clip not found")
    job = worker_queue.enqueue("regenerate_clip", clip_id, req.model_dump())
    return {"job": job}


@app.post("/api/clips/{clip_id}/reject")
def reject_clip(clip_id: str) -> Dict[str, Any]:
    with db_session() as conn:
        cur = conn.execute("UPDATE clips SET status = 'rejected', updated_at = ? WHERE id = ?", (utc_now_iso(), clip_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Clip not found")
    return {"rejected": clip_id}


@app.delete("/api/clips/{clip_id}")
def delete_clip(clip_id: str) -> Dict[str, Any]:
    with db_session() as conn:
        c = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
        if not c:
            raise HTTPException(status_code=404, detail="Clip not found")
        conn.execute("DELETE FROM clips WHERE id = ?", (clip_id,))
    for k in ["raw_clip_path", "edited_clip_path", "subtitle_ass_path", "subtitle_srt_path", "thumbnail_path", "export_path"]:
        if c[k]:
            Path(c[k]).unlink(missing_ok=True)
    return {"deleted": clip_id}


# ---------------------------------------------------------------------------
# Long-form YouTube Studio
# ---------------------------------------------------------------------------
@app.post("/api/videos/{video_id}/longform/generate")
def generate_longform(video_id: str, req: GenerateLongformRequest = GenerateLongformRequest()) -> Dict[str, Any]:
    with db_session() as conn:
        v = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not v:
            raise HTTPException(status_code=404, detail="Video not found")
        if not v["file_path"] or not Path(v["file_path"]).is_file():
            raise HTTPException(
                status_code=400,
                detail=f"Source video is currently '{v['status']}' and has not finished downloading yet. Wait until status is 'analyzed'.",
            )
        if v["status"] != "analyzed":
            raise HTTPException(
                status_code=400,
                detail=f"Source video is currently '{v['status']}'. Please wait for AI analysis to complete before building a long-form video.",
            )
        proj_id = f"lf_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO longform_projects (
                id, video_id, target_bracket, title, editing_config_json, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)
            """,
            (
                proj_id,
                video_id,
                req.target_bracket,
                f"{v['title']} ({req.target_bracket} min)",
                json.dumps(req.model_dump()),
                now,
                now,
            ),
        )
    job = worker_queue.enqueue("generate_longform", proj_id, req.model_dump())
    return {"project_id": proj_id, "job": job}


@app.get("/api/longform")
def list_longform() -> List[Dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM longform_projects ORDER BY created_at DESC").fetchall()
    res = []
    for r in rows:
        d = dict(r)
        for jf, key in [
            ("title_alternatives_json", "title_alternatives"),
            ("seo_keywords_json", "seo_keywords"),
            ("hashtags_json", "hashtags"),
            ("chapters_json", "chapters"),
            ("selected_sections_json", "selected_sections"),
            ("editing_config_json", "editing_config"),
        ]:
            d[key] = json.loads(d.pop(jf, "{}" if jf == "editing_config_json" else "[]") or "[]")
        d["preview_url"] = f"/api/media/longform/{Path(d['output_path']).name}" if d.get("output_path") else None
        d["thumbnail_url"] = f"/api/media/thumbnails/{Path(d['thumbnail_path']).name}" if d.get("thumbnail_path") else None
        res.append(d)
    return res


@app.get("/api/longform/{project_id}/export")
def download_longform_export(project_id: str):
    with db_session() as conn:
        row = conn.execute("SELECT * FROM longform_projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Long-form project not found")
    p = Path(row["export_path"] or row["output_path"] or "")
    if not p.exists():
        raise HTTPException(status_code=404, detail="Exported video missing")
    return FileResponse(path=str(p), media_type="video/mp4", filename=f"{project_id}.mp4")


# ---------------------------------------------------------------------------
# Autonomous Video Discovery
# ---------------------------------------------------------------------------
@app.get("/api/discovery")
def get_discovery() -> List[Dict[str, Any]]:
    items = list_recommendations()
    if not items:
        items = refresh_recommendations()
    return items


@app.post("/api/discovery/refresh")
def post_discovery_refresh(req: DiscoveryRefreshRequest = DiscoveryRefreshRequest()) -> List[Dict[str, Any]]:
    return refresh_recommendations(req.niches)


@app.post("/api/discovery/{item_id}/feedback")
def discovery_feedback(item_id: str, req: DiscoveryFeedbackRequest) -> Dict[str, Any]:
    with db_session() as conn:
        cur = conn.execute("UPDATE discovery_items SET status = ? WHERE id = ?", (req.status, item_id))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Discovery item not found")
    return {"id": item_id, "status": req.status}


# ---------------------------------------------------------------------------
# Publishing Authorization (12h) & Queue
# ---------------------------------------------------------------------------
@app.get("/api/publishing/authorization")
def get_auth() -> Dict[str, Any]:
    return get_publishing_auth_status()


@app.post("/api/publishing/authorize")
def post_authorize(req: AuthorizePublishingRequest) -> Dict[str, Any]:
    if not req.confirmed_by_user:
        raise HTTPException(status_code=400, detail="Explicit user confirmation required")
    return authorize_publishing_session(req.mode)


@app.post("/api/publishing/pause")
def post_pause_publishing() -> Dict[str, Any]:
    return pause_publishing_session()


@app.get("/api/publishing/queue")
def list_publish_queue() -> List[Dict[str, Any]]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM publish_queue ORDER BY created_at DESC").fetchall()
    res = []
    for r in rows:
        d = dict(r)
        d["metadata"] = json.loads(d.pop("metadata_json", "{}") or "{}")
        res.append(d)
    return res


@app.post("/api/publishing/queue")
def add_to_publish_queue(req: QueuePublishRequest) -> Dict[str, Any]:
    if req.scheduled_for is not None:
        raise HTTPException(422, "Scheduled transfers require the due dispatcher. Save a draft without a time.")
    if bool(req.clip_id) == bool(req.longform_id):
        raise HTTPException(status_code=400, detail="Provide clip_id or longform_id")

    with db_session() as conn:
        if req.clip_id:
            item = conn.execute("SELECT * FROM clips WHERE id = ?", (req.clip_id,)).fetchone()
            if not item:
                raise HTTPException(status_code=404, detail="Clip not found")
            title = item["title"]
            caption = item["caption"] or item["description"] or title
            media_path = item["export_path"] or item["edited_clip_path"]
            thumb_path = item["thumbnail_path"]
            meta = json.loads(item["platform_metadata_json"] or "{}")
            meta["keywords"] = json.loads(item["keywords_json"] or "[]")
        else:
            item = conn.execute("SELECT * FROM longform_projects WHERE id = ?", (req.longform_id,)).fetchone()
            if not item:
                raise HTTPException(status_code=404, detail="Long-form project not found")
            title = item["title"]
            caption = item["description"] or title
            media_path = item["export_path"] or item["output_path"]
            thumb_path = item["thumbnail_path"]
            meta = {"keywords": json.loads(item["seo_keywords_json"] or "[]")}

    if not media_path or not Path(media_path).is_file():
        raise HTTPException(status_code=400, detail="Rendered video file missing; render before queuing.")

    queued = []
    errors = []
    for plat in req.platforms:
        try:
            q_item = enqueue_publish_item(
                platform=plat,
                title=title,
                caption=caption,
                media_path=media_path,
                thumbnail_path=thumb_path,
                clip_id=req.clip_id,
                longform_id=req.longform_id,
                metadata=meta,
                scheduled_for=req.scheduled_for,
            )
            if q_item["status"] == "approved":
                worker_queue.enqueue("publish_item", q_item["id"], {"manual_trigger": False})
            queued.append(q_item)
        except ValueError as exc:
            errors.append({"platform": plat, "error": str(exc)})

    if not queued and errors:
        raise HTTPException(status_code=409, detail=errors)
    return {"queued": queued, "errors": errors}


def _approve_export(pub_id: str, expected: str) -> Dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM publish_queue WHERE id = ?", (pub_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Publish item not found")
        if row["platform"] != "snapchat":
            raise HTTPException(403, "External delivery requires verified rights and a destination-specific approval.")
        if row["scheduled_for"] or row["status"] != expected:
            raise HTTPException(409, "Item is scheduled or no longer eligible for this action.")
        permitted, reason = can_execute_publish(is_manual_trigger=True)
        if not permitted:
            raise HTTPException(403, reason)
        changed = conn.execute(
            "UPDATE publish_queue SET status = 'approved', error_message = NULL WHERE id = ? AND status = ?",
            (pub_id, expected),
        )
        if not changed.rowcount:
            raise HTTPException(409, "Queue item changed. Refresh and try again.")
    return worker_queue.enqueue("publish_item", pub_id, {"manual_trigger": True})


@app.post("/api/publishing/queue/{pub_id}/approve")
def approve_and_publish(pub_id: str) -> Dict[str, Any]:
    return {"approved": pub_id, "job": _approve_export(pub_id, "pending_approval")}


@app.post("/api/publishing/queue/{pub_id}/retry")
def retry_publish(pub_id: str) -> Dict[str, Any]:
    return {"retried": pub_id, "job": _approve_export(pub_id, "failed")}


@app.post("/api/publishing/queue/{pub_id}/cancel")
def cancel_publish(pub_id: str) -> Dict[str, Any]:
    with db_session() as conn:
        cur = conn.execute(
            "UPDATE publish_queue SET status = 'cancelled' WHERE id = ? AND status IN ('pending_approval','approved','scheduled','failed')", (pub_id,)
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=400, detail="Cannot cancel published or missing item")
    return {"cancelled": pub_id}


# ---------------------------------------------------------------------------
# Connected Social Accounts (Official OAuth 2.0)
# ---------------------------------------------------------------------------
@app.get("/api/accounts")
def list_social_accounts() -> Dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, platform, account_name, account_id, scopes, token_expires_at, status, connected_at, updated_at FROM social_accounts"
        ).fetchall()
        accounts = [dict(r) for r in rows]
    return {"accounts": accounts, "oauth_config": get_oauth_config_status()}


@app.get("/api/accounts/oauth/{platform}/start")
def start_oauth(platform: str) -> Dict[str, Any]:
    try:
        url = build_oauth_authorize_url(platform)
        return {"authorize_url": url}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/accounts/oauth/{platform}/callback")
def oauth_callback(platform: str, code: str = Query(...), state: str = Query(...)):
    try:
        res = handle_oauth_callback(platform, code, state)
        return HTMLResponse(
            f"<html><body style='background:#090d16;color:#f8fafc;font-family:sans-serif;padding:40px;'>"
            f"<h2>ClipForge AI — {platform.title()} Connected</h2>"
            f"<p>Account: <strong>{escape(res['account_name'])}</strong></p>"
            f"<p>You may close this window and return to ClipForge AI.</p>"
            f"</body></html>"
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Account authorization failed. Check the selected account and try again.") from exc


@app.post("/api/accounts/{platform}/disconnect")
def disconnect_account(platform: str) -> Dict[str, Any]:
    disconnect_social_account(platform)
    return {"platform": platform, "status": "disconnected"}


# ---------------------------------------------------------------------------
# Analytics & Learning Engine
# ---------------------------------------------------------------------------
@app.get("/api/analytics")
def get_analytics() -> Dict[str, Any]:
    return get_analytics_summary()


@app.post("/api/analytics/record")
def post_analytics_metric(req: RecordAnalyticsRequest) -> Dict[str, Any]:
    try:
        return record_analytics_metric(req, data_source="manual")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/analytics/sync")
def post_sync_analytics() -> Dict[str, Any]:
    return sync_youtube_published_metrics()


# ---------------------------------------------------------------------------
# Settings (Server-side Env Keys Masked; Non-secret Preferences Editable)
# ---------------------------------------------------------------------------
@app.get("/api/settings")
def get_settings_endpoint() -> Dict[str, Any]:
    return {
        "app_settings": get_all_app_settings(),
        "runtime_config": {
            "llm_provider": settings.llm_provider,
            "llm_model": settings.llm_model,
            "ollama_base_url": settings.ollama_base_url,
            "thumbnail_provider": settings.thumbnail_provider,
            "whisper_model": settings.whisper_model,
            "storage_root": str(settings.storage_dir),
            "default_video_quality": settings.default_video_quality,
            "processing_chunk_seconds": settings.processing_chunk_seconds,
            "max_workers": settings.max_workers,
        },
        "secrets_status": get_masked_env_status(),
    }


@app.put("/api/settings")
def update_settings_endpoint(req: SettingsUpdateRequest) -> Dict[str, Any]:
    editable = (SECRET_ENV_KEYS - {"TOKEN_ENCRYPTION_KEY"}) | {
        "LLM_PROVIDER", "LLM_MODEL", "OLLAMA_BASE_URL", "THUMBNAIL_PROVIDER", "WHISPER_MODEL",
    }
    if any(k not in editable or any(c in v for c in "\r\n\0") for k, v in (req.env_updates or {}).items()):
        raise HTTPException(422, "Unsupported configuration change")
    if req.app_settings:
        for k, v in req.app_settings.items():
            if k in {"media_budget", "home_v3"}:
                continue
            set_app_setting(k, v)
    if req.env_updates:
        update_env_values(req.env_updates)
    log_activity("info", "settings", "Updated ClipForge AI settings")
    return get_settings_endpoint()


# Serve built React frontend if present (when running unified server via run.py)
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="frontend-assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")
        index_file = FRONTEND_DIST / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        raise HTTPException(status_code=404)
