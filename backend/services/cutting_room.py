"""Local versioned assembly service. No delivery side effects."""

import hashlib
import json
import threading
import uuid
from pathlib import Path
import cv2
import av
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import Field

from backend.config import settings
from backend.database import db_session, utc_now_iso, get_app_setting, set_app_setting
from backend.services import composition, compositor, mix, director
from backend.services.sequence import Sequence, Strict, migrate
from backend.services.worker_queue import worker_queue
from backend import resources
from backend.utils.ffmpeg_helper import run_ffmpeg
from typing import Literal

router = APIRouter(prefix="/api/assembly")
preview_lock = threading.BoundedSemaphore(2)


def initialize():
    with db_session() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS assemblies (
            project TEXT, revision INTEGER, decisions TEXT NOT NULL, stamp TEXT NOT NULL,
            created TEXT NOT NULL, output TEXT, checks TEXT, PRIMARY KEY(project,revision))""")
        db.execute("""CREATE TABLE IF NOT EXISTS clip_opinions(
            id INTEGER PRIMARY KEY, clip TEXT NOT NULL, media TEXT NOT NULL, verdict TEXT NOT NULL,
            created TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS media_catalog(
            asset TEXT PRIMARY KEY, stamp TEXT, digest TEXT, label TEXT)""")
    worker_queue.register_handler("assemble", render_job)
    cv2.setNumThreads(1)


class Preferences(Strict):
    name: str = Field(default="", max_length=32)
    order: list[str] = Field(default_factory=list, max_length=12)
    hidden: list[str] = Field(default_factory=list, max_length=12)
    wide: list[str] = Field(default_factory=list, max_length=12)


@router.get("/preferences/home")
def home():
    return get_app_setting("home_v3", None)


@router.put("/preferences/home")
def update_home(p: Preferences):
    if len(set(p.order)) != len(p.order) or any(len(n) > 48 for n in p.order + p.hidden + p.wide):
        raise HTTPException(422, "Check section names")
    set_app_setting("home_v3", p.model_dump())
    return p


def validate(key, edit, render=False):
    composition.source(key)
    files, info = {}, {}
    for tr in edit.tracks:
        for c in tr.clips:
            if not c.source:
                continue
            if c.source not in files:
                files[c.source], info[c.source] = composition.source(c.source)
            if c.offset + c.length * c.speed > round(info[c.source]["duration_seconds"] * 1000) + 0.01:
                raise HTTPException(422, "Source handles are too short for this speed and length")
    policy = resources.current()
    max_active = {"responsive": 4, "balanced": 8, "custom": min(16, 2 * policy.encode), "throughput": 16}[
        policy.mode
    ]
    events = sorted(
        (time, delta)
        for tr in edit.tracks
        if tr.kind == "video" and tr.visible
        for c in tr.clips
        for time, delta in ((c.start, 1), (c.start + c.length, -1))
    )
    depth = 0
    for _, d in events:
        depth += d
        if render and depth > max_active:
            raise HTTPException(422, "Reduce overlapping video or choose a larger media budget")
    return files


def fingerprint(files):
    return json.dumps({k: composition.stamp(f) for k, f in files.items()}, sort_keys=True)


class BatchLabel(Strict):
    ids: list[str] = Field(min_length=1, max_length=100)
    label: str = Field(max_length=60)


@router.get("/library/catalog")
def catalog():
    with db_session() as db:
        rows = db.execute("""WITH uses AS (
           SELECT node.value AS asset, count(DISTINCT a.rowid) AS total
           FROM assemblies a, json_tree(a.decisions) node WHERE node.key='source'
           GROUP BY node.value
        ), shorts AS (
           SELECT video_id,count(*) AS total FROM clips GROUP BY video_id
        )
        SELECT v.id AS asset,m.label,m.digest,m.stamp,v.file_path,
               coalesce(shorts.total,0) AS generated,coalesce(uses.total,0) AS edits
        FROM videos v LEFT JOIN media_catalog m ON m.asset=v.id
        LEFT JOIN uses ON uses.asset=v.id LEFT JOIN shorts ON shorts.video_id=v.id""").fetchall()
    result = {}
    root = settings.ensure_directories()["originals"].resolve()
    for r in rows:
        try:
            path = Path(r["file_path"] or "")
            valid = (
                bool(r["stamp"]) and path.resolve().parent == root and r["stamp"] == composition.stamp(path)
            )
        except OSError:
            valid = False
        result[r["asset"]] = dict(
            label=r["label"],
            digest=r["digest"] if valid else None,
            generated=r["generated"],
            edits=r["edits"],
        )
    return result


@router.post("/library/label")
def label(batch: BatchLabel):
    with db_session() as db:
        for key in set(batch.ids):
            if not db.execute("SELECT id FROM videos WHERE id=?", (key,)).fetchone():
                raise HTTPException(404, "Source unavailable")
            db.execute(
                """INSERT INTO media_catalog(asset,label) VALUES (?,?)
                       ON CONFLICT(asset) DO UPDATE SET label=excluded.label""",
                (key, batch.label.strip()),
            )
    return catalog()


@router.post("/{key}/fingerprint")
def fingerprint_asset(key: str):
    file, _ = composition.source(key)
    before = composition.stamp(file)
    with file.open("rb") as fp:
        digest = hashlib.file_digest(fp, "sha256").hexdigest()
    if composition.stamp(file) != before:
        raise HTTPException(409, "Source changed during hashing")
    with db_session() as db:
        db.execute(
            """INSERT INTO media_catalog(asset,stamp,digest) VALUES (?,?,?)
          ON CONFLICT(asset) DO UPDATE SET stamp=excluded.stamp,digest=excluded.digest""",
            (key, before, digest),
        )
    return dict(digest=digest)


@router.post("/review/{clip}")
def review(clip: str, action: Literal["approve", "reject", "thumbnail"], ms: int = Query(default=0, ge=0)):
    with db_session() as db:
        r = db.execute("SELECT edited_clip_path FROM clips WHERE id=?", (clip,)).fetchone()
    dirs = settings.ensure_directories()
    f = Path(r[0]).resolve() if r and r[0] else None
    if not f or not f.is_file() or f.parent != dirs["clips"].resolve():
        raise HTTPException(404, "Render this short first")
    stamp = composition.stamp(f)
    if action == "thumbnail":
        thumb = dirs["thumbnails"] / ("pick-" + uuid.uuid4().hex + ".jpg")
        run_ffmpeg(["-ss", str(ms / 1000), "-i", str(f), "-frames:v", "1", "-q:v", "2", str(thumb)])
        if not thumb.is_file():
            raise HTTPException(422, "Choose a frame inside the short")
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT edited_clip_path FROM clips WHERE id=?", (clip,)).fetchone()
        if not current or current[0] != r[0] or composition.stamp(f) != stamp:
            raise HTTPException(409, "Short changed during review")
        if action == "thumbnail":
            db.execute(
                "UPDATE clips SET thumbnail_path=?,updated_at=? WHERE id=?", (str(thumb), utc_now_iso(), clip)
            )
        else:
            db.execute(
                "INSERT INTO clip_opinions(clip,media,verdict,created) VALUES(?,?,?,?)",
                (clip, stamp, action, utc_now_iso()),
            )
    return dict(action=action)


@router.get("/{key}/peaks")
def waveform(
    key: str,
    start: int = Query(0, ge=0),
    length: int = Query(30000, ge=50, le=1200000),
    bins: int = Query(360, ge=10, le=1500),
):
    file, _ = composition.source(key)
    folder = settings.ensure_directories()["thumbnails"] / "waveforms"
    folder.mkdir(exist_ok=True)
    path = folder / f"v2-{composition.stamp(file)}-{start}-{length}-{bins}.json"
    if not path.exists():
        values = mix.peaks(file, start, length, bins)
        stage = path.with_suffix("." + uuid.uuid4().hex)
        stage.write_text(json.dumps(values))
        stage.replace(path)
    return FileResponse(
        path, media_type="application/json", headers={"Cache-Control": "private, max-age=600"}
    )


@router.get("/{key}/alignment")
def alignment(key: str):
    composition.source(key)
    return director.evidence(key, True)


@router.get("/{key}/plans")
def plans(key: str):
    composition.source(key)
    return director.evidence(key)


@router.get("/{key}/migration")
def legacy(key: str, revision: int | None = None):
    data = composition.versions(key, revision)
    if not data["edit"]:
        raise HTTPException(404, "Save a Timeline edit to import it")
    old, _, _ = composition.read_version(key, revision or data["history"][0]["revision"])
    return migrate(key, old)


@router.get("/{key}")
def project(key: str, revision: int | None = None):
    composition.source(key)
    with db_session() as db:
        rows = db.execute(
            "SELECT revision,created,output IS NOT NULL AS ready FROM assemblies WHERE project=? ORDER BY revision DESC",
            (key,),
        ).fetchall()
        rev = revision if revision is not None else (rows[0][0] if rows else 0)
        row = db.execute("SELECT * FROM assemblies WHERE project=? AND revision=?", (key, rev)).fetchone()
    if revision is not None and not row:
        raise HTTPException(404, "Unknown edit version")
    return dict(
        history=[dict(r) for r in rows],
        edit=json.loads(row["decisions"]) if row else None,
        qc=json.loads(row["checks"]) if row and row["checks"] else None,
    )


@router.post("/{key}")
def save(key: str, edit: Sequence, base: int):
    files = validate(key, edit)
    stamp = fingerprint(files)
    data = edit.model_dump_json()
    if len(data) > 4_000_000:
        raise HTTPException(422, "Project decisions exceed 4 MB")
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        prev = db.execute(
            "SELECT * FROM assemblies WHERE project=? ORDER BY revision DESC LIMIT 1", (key,)
        ).fetchone()
        if prev and data == prev["decisions"] and stamp == prev["stamp"]:
            return {"revision": prev["revision"]}
        if base != (prev["revision"] if prev else 0):
            raise HTTPException(409, "Another version was saved. Reload to continue.")
        db.execute(
            "INSERT INTO assemblies VALUES (?,?,?,?,?,NULL,NULL)", (key, base + 1, data, stamp, utc_now_iso())
        )
    return {"revision": base + 1}


def read(key, revision, render=False):
    with db_session() as db:
        row = db.execute(
            "SELECT * FROM assemblies WHERE project=? AND revision=?", (key, revision)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Revision unavailable")
    edit = Sequence.model_validate_json(row["decisions"])
    files = validate(key, edit, render)
    if fingerprint(files) != row["stamp"]:
        raise HTTPException(409, "Source changed. Review and save a new version.")
    return edit, files, row["output"]


@router.post("/{key}/match")
def match(key: str, edit: Sequence, part: str):
    """Suggest a nearby source in-point using downsampled frame similarity."""
    files = validate(key, edit, True)
    video = [c for tr in edit.tracks if tr.kind == "video" and tr.visible for c in tr.clips]
    incoming = next((c for c in video if c.id == part), None)
    if not incoming or incoming.start < 1:
        raise HTTPException(422, "Select the incoming clip after a cut")
    previous = next((c for c in reversed(video) if c.start < incoming.start <= c.start + c.length), None)
    if not previous:
        raise HTTPException(422, "Move the incoming clip next to a visible shot")
    _, info = composition.source(incoming.source)
    last = int(info["duration_seconds"] * 1000 - incoming.length * incoming.speed)
    moments = sorted(set(max(0, min(last, incoming.offset + i * 125)) for i in range(-8, 9)))
    if len(moments) < 2:
        raise HTTPException(422, "Shorten the incoming shot to leave a source handle")
    if not preview_lock.acquire(timeout=4):
        raise HTTPException(429, "Preview busy. Retry shortly.")

    def samples(path, times):
        reader = compositor.Reader(path, times[0])
        try:
            return [cv2.resize(reader.read(t), (40, 24), interpolation=cv2.INTER_AREA) for t in times]
        finally:
            reader.file.close()

    try:
        target = previous.offset + (incoming.start - previous.start - 1) * previous.speed
        reference = samples(files[previous.source], [target])[0]
        options = samples(files[incoming.source], moments)
        scores = [
            (round(float(cv2.absdiff(reference, img).mean()), 3), abs(t - incoming.offset), t)
            for img, t in zip(options, moments)
        ]
        error, _, offset = min(scores)
        return dict(offset=offset, mean_error=error, tested=len(options))
    except Exception as exc:
        raise HTTPException(422, "Cannot compare these source frames") from exc
    finally:
        preview_lock.release()


@router.post("/{key}/still")
def still(key: str, edit: Sequence, ms: int = Query(ge=0)):
    files = validate(key, edit, True)
    if not preview_lock.acquire(timeout=4):
        raise HTTPException(429, "Preview busy. Retry shortly.")
    scene = compositor.Scene(edit, files)
    try:
        index = min(ms, edit.duration - 1) * edit.fps // 1000
        image = scene.draw(index * 1000 / edit.fps)
        ok, data = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok:
            raise ValueError()
        return Response(data.tobytes(), media_type="image/png", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise HTTPException(422, "Preview unavailable. Check source and caption bounds.") from exc
    finally:
        scene.close()
        preview_lock.release()


@router.post("/{key}/{revision}/render")
def render(key: str, revision: int):
    _, _, output = read(key, revision, True)
    if output and Path(output).is_file():
        return {"status": "completed"}
    job = worker_queue.enqueue("assemble", f"{key}:{revision}", max_attempts=1)
    return {"job": job["id"], "status": job["status"]}


@router.get("/{key}/{revision}/film")
def film(key: str, revision: int):
    _, _, output = read(key, revision)
    if not output or not Path(output).is_file():
        raise HTTPException(409, "Render this version first")
    return FileResponse(output, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})


def digest_file(file: Path):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@router.get("/{key}/{revision}/lineage")
def lineage(key: str, revision: int):
    """Review evidence only. Never issue a license or create a publishing job."""
    edit, files, output = read(key, revision)
    checks = project(key, revision)["qc"] or {}
    if not output or not Path(output).is_file() or "source_sha256" not in checks:
        raise HTTPException(409, "A new checked render with source evidence is required")
    if checks["source_sha256"] != {k: digest_file(p) for k, p in files.items()} or checks[
        "sha256"
    ] != digest_file(Path(output)):
        raise HTTPException(409, "Review interrupted because the media changed")
    if checks["decisions_sha256"] != edit.decision_digest():
        raise HTTPException(409, "The checked edit changed")
    data = dict(source=f"assembly:{key}:{revision}", edit=edit.model_dump(), checks=checks)
    return Response(
        json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(),
        media_type="application/json",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": 'attachment; filename="lineage.json"',
        },
    )


def render_job(job_id, target, payload, progress_cb):
    key, version = target.rsplit(":", 1)
    revision = int(version)
    edit, files, _ = read(key, revision, True)
    dest = settings.ensure_directories()["exports"] / f"assembly-{uuid.uuid4().hex}.mp4"
    original = {k: digest_file(p) for k, p in files.items()}
    sound = {}
    for k, f in files.items():
        with av.open(str(f)) as container:
            sound[k] = bool(container.streams.audio)
    qc = compositor.render(edit, files, sound, dest, progress_cb)
    read(key, revision)
    if original != {k: digest_file(p) for k, p in files.items()}:
        raise ValueError("An original changed during render")
    qc["source_sha256"] = original
    qc["decisions_sha256"] = edit.decision_digest()
    qc["sha256"] = digest_file(dest)
    progress_cb(99, "Revision checked")
    with db_session() as db:
        db.execute(
            "UPDATE assemblies SET output=?,checks=? WHERE project=? AND revision=?",
            (str(dest), json.dumps(qc), key, revision),
        )
    return qc
