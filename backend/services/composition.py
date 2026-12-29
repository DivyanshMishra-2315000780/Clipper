"""Local non-destructive timeline. Untrusted inputs never supply paths or filter code."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.config import settings
from backend.database import db_session, utc_now_iso
from backend.services.worker_queue import worker_queue
from backend.utils.ffmpeg_helper import escape_ffmpeg_filter_path, probe_video, run_ffmpeg

router = APIRouter(prefix="/api/edit")
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class Range(Decision):
    start: int = Field(ge=0, le=86400000)
    end: int = Field(gt=0, le=86400000)

    @model_validator(mode="after")
    def ordered(self):
        if self.end - self.start < 80:
            raise ValueError("Each interval needs at least 80 ms")
        return self


class Point(Decision):
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)


class Layer(Point):
    scale: float = Field(ge=0.1, le=3)
    angle: float = Field(ge=-180, le=180)
    opacity: float = Field(ge=0, le=1)
    visible: bool = True
    locked: bool = False
    finish: Point | None = None


class Footage(Layer):
    fill: bool = False
    anchor: Point = Field(default_factory=lambda: Point(x=50, y=50))


class Insert(Footage, Range):
    source: str = Field(pattern=r"^[\w-]{1,100}$")


class Cue(Range):
    text: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def no_markup(self):
        if not self.text.strip() or re.search(r"[{}\\\x00-\x1f]", self.text):
            raise ValueError("Use plain text without line breaks or ASS markup")
        return self


class Lettering(Layer):
    font: Literal["Arial", "Georgia", "Nirmala UI"]
    color: str = Field(pattern=r"^#[a-fA-F0-9]{6}$")
    animation: Literal["none", "fade", "pop"] = "none"
    size: int = Field(ge=20, le=140)


class Composition(Decision):
    version: Literal[1]
    ratio: Literal["9:16", "16:9", "1:1"]
    video: Footage
    segments: list[Range] = Field(min_length=1, max_length=24)
    overlay: Insert | None = None
    captions: Lettering
    title: Lettering
    graphic: Cue | None = None
    cues: list[Cue] = Field(max_length=300)
    gain: float = Field(ge=0, le=1)
    mute: bool
    saturation: float = Field(ge=0, le=2)

    @property
    def length(self):
        return sum(s.end - s.start for s in self.segments)

    @model_validator(mode="after")
    def valid(self):
        if self.length > 120000:
            raise ValueError("Edits are limited to two minutes")
        if any(v and v.end > self.length for v in [*self.cues, self.overlay, self.graphic]):
            raise ValueError("Layer extends beyond the cut")
        if any(a.end > b.start for a, b in zip(self.cues, self.cues[1:])):
            raise ValueError("Cues must be ordered and non-overlapping")
        return self


def initialize():
    with db_session() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS composition_versions(
            source TEXT NOT NULL, revision INTEGER NOT NULL, decisions TEXT NOT NULL,
            media_stamp TEXT NOT NULL, created TEXT NOT NULL, output TEXT,
            PRIMARY KEY(source,revision))""")


def source(key):
    with db_session() as db:
        row = db.execute("SELECT * FROM videos WHERE id=?", (key,)).fetchone()
    folder = settings.ensure_directories()["originals"].resolve()
    file = Path(row["file_path"]).resolve() if row and row["file_path"] else None
    if not file or file.parent != folder or not file.is_file():
        raise HTTPException(404, "Original unavailable. Restore the uploaded source.")
    return file, row


def stamp(file):
    state = file.stat()
    return hashlib.sha256(f"{file.name}/{state.st_size}/{state.st_mtime_ns}".encode()).hexdigest()


def inputs(key, edl):
    main, row = source(key)
    if max(i.end for i in edl.segments) > round(row["duration_seconds"] * 1000):
        raise HTTPException(422, "Trim exceeds the uploaded video")
    files = [main]
    if edl.overlay:
        insert, info = source(edl.overlay.source)
        if edl.overlay.end - edl.overlay.start > round(info["duration_seconds"] * 1000):
            raise HTTPException(422, "Overlay exceeds available footage")
        files.append(insert)
    return files, ",".join(map(stamp, files))


_preview_workers = threading.BoundedSemaphore(2)


@router.get("/{key}/poster")
def poster(key: str, ms: int = 0, proxy: bool = False):
    """Small local derivatives, built only on demand. Never seek a remote URL."""
    file, row = source(key)
    ms = min(max(0, ms), max(0, int(row["duration_seconds"] * 1000) - 150))
    suffix = ".mp4" if proxy else ".jpg"
    cache = settings.ensure_directories()["thumbnails"] / "preview"
    cache.mkdir(exist_ok=True)
    dest = cache / (stamp(file) + ("-proxy" if proxy else f"-{ms//250}") + suffix)
    if not dest.exists():
        options = (["-t", "8", "-vf", "fps=15,scale=480:-2", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-preset", "veryfast", "-movflags", "+faststart"]
                   if proxy else ["-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4"])
        with _preview_workers, tempfile.TemporaryDirectory(dir=cache) as temp:
            if dest.exists():
                return FileResponse(dest, headers={"Cache-Control": "private, max-age=900"})
            candidate = Path(temp) / ("sample" + suffix)
            try:
                run_ffmpeg(["-ss", str(0 if proxy else ms//250/4), "-threads", "2", "-i", str(file), "-an",
                            *options, "-threads", "2", str(candidate)], timeout=40)
                if not dest.exists():
                    os.replace(candidate, dest)
            except (RuntimeError, OSError) as e:
                raise HTTPException(422, "Preview cannot be decoded") from e
    return FileResponse(dest, headers={"Cache-Control": "private, max-age=900"})


@router.get("/{key}")
def versions(key: str, revision: int | None = None):
    source(key)
    with db_session() as db:
        rows = db.execute("""SELECT revision,created,output IS NOT NULL AS ready FROM composition_versions
                             WHERE source=? ORDER BY revision DESC""", (key,)).fetchall()
        selected = revision if revision is not None else (rows[0][0] if rows else None)
        row = db.execute("SELECT decisions FROM composition_versions WHERE source=? AND revision=?",
                         (key, selected)).fetchone()
    if revision is not None and not row:
        raise HTTPException(404, "Revision unavailable")
    return {"history": [dict(r) for r in rows], "edit": json.loads(row[0]) if row else None}


@router.post("/{key}")
def save(key: str, edit: Composition, base: int):
    _, signature = inputs(key, edit)
    payload = edit.model_dump_json()
    with db_session() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT revision,decisions,media_stamp FROM composition_versions
                           WHERE source=? ORDER BY revision DESC LIMIT 1""", (key,)).fetchone()
        if row and row[1] == payload and row[2] == signature:
            return {"revision": row[0]}
        if base != (row[0] if row else 0):
            raise HTTPException(409, "Another edit was saved. Reload before making a new version.")
        db.execute("INSERT INTO composition_versions VALUES (?,?,?,?,?,NULL)",
                   (key, base+1, payload, signature, utc_now_iso()))
    return {"revision": base+1}


def read_version(key, revision):
    with db_session() as db:
        row = db.execute("SELECT * FROM composition_versions WHERE source=? AND revision=?",
                         (key, revision)).fetchone()
    if not row:
        raise HTTPException(404, "No saved revision")
    edit = Composition.model_validate_json(row["decisions"])
    files, signature = inputs(key, edit)
    if signature != row["media_stamp"]:
        raise HTTPException(409, "Source changed since this revision")
    return edit, files, row["output"]


@router.post("/{key}/{revision}/render")
def render(key: str, revision: int):
    _, _, output = read_version(key, revision)
    if output and Path(output).is_file():
        return {"status": "completed"}
    job = worker_queue.enqueue("render_composition", f"{key}:{revision}", max_attempts=1)
    return {"status": job["status"], "job": job["id"]}


@router.get("/{key}/{revision}/export")
def export(key: str, revision: int):
    _, _, output = read_version(key, revision)
    if not output or not Path(output).is_file():
        raise HTTPException(409, "Render this version first")
    return FileResponse(output, media_type="video/mp4", filename=f"Clipper-v{revision}.mp4")


def ass_time(ms):
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    return f"{h}:{m:02}:{rem//1000:02}.{rem%1000//10:02}"


def titles(path, edit, w, h):
    lines = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,64,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,5,45,45,30,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""]
    for level, layer, cues in [(0, edit.title, [edit.graphic]), (1, edit.captions, edit.cues)]:
        if not layer.visible:
            continue
        for cue in cues:
            if not cue:
                continue
            def at(t):
                p = t / edit.length
                end = layer.finish or layer
                return f"{w*(layer.x+(end.x-layer.x)*p)/100:.2f},{h*(layer.y+(end.y-layer.y)*p)/100:.2f}"
            col = layer.color
            fx = {"none": "", "fade": r"\fad(160,0)",
                  "pop": r"\fscx75\fscy75\t(0,150,\fscx100\fscy100)"}[layer.animation]
            tags = (rf"\move({at(cue.start)},{at(cue.end)})\fn{layer.font}\fs{round(layer.size*layer.scale)}"
                    rf"\frz{-layer.angle}\1c&H{col[5:7]}{col[3:5]}{col[1:3]}&\alpha&H{round((1-layer.opacity)*255):02X}&{fx}")
            lines.append(f"Dialogue: {level},{ass_time(cue.start)},{ass_time(cue.end)},Default,,0,0,0,,"
                         + "{" + tags + "}" + cue.text)
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")


def compose(edit, files, destination):
    w, h = SIZES[edit.ratio]
    total = edit.length / 1000
    info = probe_video(files[0])
    audio = info["has_audio"] and not edit.mute
    args, filters, links = [], [], []
    for i, cut in enumerate(edit.segments):
        args.extend(["-ss", str(cut.start/1000), "-t", str((cut.end-cut.start)/1000), "-i", str(files[0])])
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
        links.append(f"[v{i}]")
        if audio:
            filters.append(f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]")
            links.append(f"[a{i}]")
    n = len(edit.segments)
    filters.append(f"{''.join(links)}concat=n={n}:v=1:a={int(audio)}[base]" + ("[voice]" if audio else ""))
    if audio:
        filters.append(f"[voice]volume={edit.gain}[sound]")
    fps = max(1, min(60, info["fps"]))
    filters.append(f"color=black:s={w}x{h}:d={total}:r={fps}[canvas]")
    previous = "canvas"
    if not edit.video.visible:
        filters.append("[base]nullsink")
    for i, layer in enumerate([edit.video, edit.overlay]):
        if not layer or not layer.visible:
            continue
        delay = 0
        if i:
            args.extend(["-t", str((layer.end-layer.start)/1000), "-i", str(files[1])])
            delay = layer.start/1000
        raw = str(n)+":v" if i else "base"
        max_scale = layer.scale
        width, height = [max(2, round(d*max_scale/2)*2) for d in (w,h)]
        grade = "" if i else f"eq=saturation={edit.saturation},"
        rot = f"rotate={layer.angle}*PI/180:ow=rotw(iw*0+{math.radians(layer.angle)}):oh=roth({math.radians(layer.angle)}):c=none," if layer.angle else ""
        crop = ""
        if layer.fill:
            crop = (f"crop=w='min(iw,ih*{w}/{h})':h='min(ih,iw*{h}/{w})':"
                    f"x='(iw-ow)*{layer.anchor.x}/100':y='(ih-oh)*{layer.anchor.y}/100',")
        sizing = "" if layer.fill else ":force_original_aspect_ratio=decrease:force_divisible_by=2"
        filters.append(f"[{raw}]{crop}scale={width}:{height}{sizing},"
                       f"setsar=1,{grade}format=rgba,{rot}colorchannelmixer=aa={layer.opacity},"
                       f"setpts=PTS-STARTPTS+{delay}/TB[block{i}]")
        end = layer.finish or layer
        x = f"{w}*({layer.x}+({end.x-layer.x})*t/{total})/100-w/2"
        y = f"{h}*({layer.y}+({end.y-layer.y})*t/{total})/100-h/2"
        when = f":enable='gte(t,{delay})*lt(t,{layer.end/1000})'" if i else ""
        filters.append(f"[{previous}][block{i}]overlay=x='{x}':y='{y}'{when}[mix{i}]")
        previous = f"mix{i}"
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        script = Path(tmp) / "titles.ass"
        titles(script, edit, w, h)
        filters.append(f"[{previous}]ass='{escape_ffmpeg_filter_path(script)}'[out]")
        run_ffmpeg([*args, "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
                    "-map", "[out]", *(["-map", "[sound]", "-ar", "48000", "-c:a", "aac"] if audio else []),
                    "-t", str(total), "-c:v", "libx264", "-preset", "veryfast", "-threads", "4", "-crf", "18",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destination)])
    result = probe_video(destination)
    if (result["width"], result["height"]) != (w, h) or abs(result["duration_seconds"] - total) > max(0.08, 1/fps):
        raise ValueError("Composition failed frame size or duration check")


def render_job(job_id, target, payload, progress_cb):
    key, version = target.rsplit(":", 1)
    revision = int(version)
    edl, files, _ = read_version(key, revision)
    dest = settings.ensure_directories()["exports"] / f"edit-{uuid.uuid4().hex}.mp4"
    progress_cb(12, "Compositing saved version")
    compose(edl, files, dest)
    read_version(key, revision)
    progress_cb(95, "Frame dimensions and duration checked")
    with db_session() as db:
        db.execute("UPDATE composition_versions SET output=? WHERE source=? AND revision=?",
                   (str(dest), key, revision))
    return {"revision": revision}
