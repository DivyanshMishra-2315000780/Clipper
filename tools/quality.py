"""Local-only evaluation. Use python -m tools.quality [scan|run|judge]."""

from __future__ import annotations
import math
import hashlib, json, os, random, re, sqlite3, sys, time, uuid, threading
from pathlib import Path
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

INPUT = Path("G:/Clipper-Benchmark-Input")
OUTPUT = Path("G:/Clipper-Benchmark-Output")
CATEGORIES = (
    "English podcast",
    "Hindi podcast",
    "Hinglish conversation",
    "Two-speaker interview",
    "Educational lecture",
    "Gaming footage",
    "Technology tutorial",
    "Business interview",
    "Screen recording",
    "Long-form discussion",
)
METRICS = (
    "Hook",
    "Narrative completeness",
    "Context",
    "Caption accuracy",
    "Framing",
    "Pacing",
    "Audio",
    "Visual polish",
    "Overall preference",
    "Publication readiness",
)
CUTS = ("control", "dialogue", "accent", "clean", "portrait")


def save(file, value):
    with file.open("x", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)


def safe(file, parent):
    return (
        not file.is_symlink()
        and file.resolve().parent == parent.resolve()
        and file.is_file()
        and file.stat().st_nlink == 1
    )


def intake(folder=INPUT):
    """Read metadata first. Only hash the named, authorized sibling after checking rights."""
    if folder.resolve() != folder.absolute() or folder.is_symlink():
        raise ValueError("Use a regular directory")
    seen = set()
    for sidecar in sorted(folder.glob("*.json")):
        if not safe(sidecar, folder) or sidecar.stat().st_size > 4_000_000:
            raise ValueError("Invalid sidecar")
        meta = json.loads(sidecar.read_text(encoding="utf-8-sig"))
        name = meta.get("file", "")
        if (
            not re.fullmatch(r"[\w .-]+\.(?:mp4|mkv|mov|webm)", name, re.I)
            or meta.get("category") not in CATEGORIES
            or meta.get("authorized_local_edit_and_review") is not True
            or not str(meta.get("rights_evidence") or "").strip()
            or not re.fullmatch("[a-f0-9]{64}", meta.get("sha256", ""))
        ):
            raise ValueError("Missing approval, category, rights evidence or checksum")
        file = folder / name
        if not safe(file, folder):
            raise ValueError("Expected a direct, regular input file")
        with file.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != meta["sha256"] or digest in seen:
            raise ValueError("Changed or duplicate fixture")
        seen.add(digest)
        yield file, meta


def wer(reference, actual):
    def words(value):
        return re.sub(r"[^\w\u0900-\u097F]+", " ", value.casefold()).split()

    ref, hyp = words(reference), words(actual)
    if not ref:
        return None
    if len(ref) * len(hyp) > 75_000_000:
        raise ValueError("Split the reference into shorter transcripts")
    prev = list(range(len(hyp) + 1))
    for i, w in enumerate(ref, 1):
        row = [i]
        for j, v in enumerate(hyp, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + (w != v)))
        prev = row
    return dict(reference_words=len(ref), errors=prev[-1], wer=prev[-1] / len(ref))


def variant(key, plan, cues, style):
    from backend.services.sequence import Sequence

    source = dict(
        id="picture",
        kind="video",
        name="Source",
        dialogue=style != "control",
        compress=style == "dialogue",
        clips=[
            dict(
                id="main",
                source=key,
                start=0,
                length=plan["length"],
                offset=plan["start"],
                fill=style == "portrait",
                values={"saturation": 1.1 if style == "accent" else 1},
            )
        ],
    )
    tracks = [source]
    if cues and style != "control":
        caps = [
            dict(
                **cue,
                id="cue" + str(i),
                font="Nirmala UI",
                size=54 if style == "clean" else 70,
                emphasis={"clean": "none", "accent": "karaoke"}.get(style, "word"),
                values={"y": 78},
            )
            for i, cue in enumerate(cues)
        ]
        tracks.append(dict(id="captions", name="Speech", kind="text", clips=caps))
    return Sequence(
        version=2,
        tracks=tracks,
        ratio="9:16" if style == "portrait" else "16:9",
        normalize=style != "control",
    )


def srt(cues):
    def stamp(t):
        return f"{t//3600000:02}:{(t//60000)%60:02}:{(t//1000)%60:02},{t%1000:03}"

    return "".join(
        f'{i}\n{stamp(c["start"])} --> {stamp(c["start"]+c["length"])}\n{c["text"]}\n\n'
        for i, c in enumerate(cues, 1)
    )


def process(client, source, meta, folder):
    from backend.services import cutting_room, compositor
    import av

    t = time.monotonic()
    with source.open("rb") as f:
        res = client.post(
            "/api/videos/upload",
            data={"auto_analyze": "false"},
            files={"files": ("fixture" + source.suffix, f, "video/mp4")},
        )
    res.raise_for_status()
    key = res.json()["uploaded"][0]["video"]["id"]
    path, _ = cutting_room.composition.source(key)
    with path.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != meta["sha256"]:
            raise ValueError("Changed input")
    job = client.post(
        "/api/videos/" + key + "/analyze", json={"include_vision": True, "chunk_seconds": 600}
    ).json()["job"]["id"]
    while time.monotonic() - t < 21600:
        record = next((j for j in client.get("/api/jobs").json() if j["id"] == job), None)
        if record and record["status"] == "completed":
            break
        if record and record["status"] in ("failed", "cancelled"):
            raise RuntimeError("Analysis failed")
        time.sleep(1)
    else:
        raise TimeoutError()
    d = client.get("/api/videos/" + key).json()
    transcript = d["transcript"]
    elapsed = time.monotonic() - t
    plans = cutting_room.plans(key)
    words = cutting_room.alignment(key)
    save(
        folder / "analysis.json",
        dict(
            category=meta["category"],
            language=meta.get("language") or "unannotated",
            cue_starts=[w["start"] for w in words],
            sha256=meta["sha256"],
            elapsed=elapsed,
            transcript=transcript,
            scenes=d["scenes"],
            moments=plans,
            domain=d["video"]["content_domain"],
            highlights=d["highlights"],
            accuracy=wer(meta.get("reference", ""), transcript["full_text"]),
        ),
    )
    (folder / "aligned.srt").write_text(srt(words), encoding="utf-8")
    if not plans:
        return 0
    plan = plans[0]
    cues = [
        dict(c, start=c["start"] - plan["start"])
        for c in words
        if c["start"] >= plan["start"] and c["start"] + c["length"] <= plan["start"] + plan["length"]
    ]
    (folder / "selection.srt").write_text(srt(cues), encoding="utf-8")
    with av.open(str(path)) as video:
        audio = bool(video.streams.audio)
    for name in CUTS:
        edit = variant(key, plan, cues, name)
        files = cutting_room.validate(key, edit, True)
        start = time.monotonic()
        qc = compositor.render(edit, files, {key: audio}, folder / (name + ".mp4"), lambda *_: None)
        save(folder / (name + ".json"), dict(edit=edit.model_dump(), qc=qc, seconds=time.monotonic() - start))
    return len(CUTS)


def run(fixtures):
    if not fixtures:
        return
    from backend.sandbox import configure_sandbox

    configure_sandbox(Path(__file__).resolve().parents[1])
    from backend.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        for file, meta in fixtures:
            folder = OUTPUT / uuid.uuid4().hex
            folder.mkdir()
            peak = [0, 0]
            root = psutil.Process()
            stop = threading.Event()

            def sample():
                while not stop.wait(0.4):
                    try:
                        procs = [root, *root.children(recursive=True)]
                        peak[0] = max(peak[0], sum(p.memory_info().rss for p in procs))
                        peak[1] = max(peak[1], sum(p.num_threads() for p in procs))
                    except psutil.Error:
                        pass

            monitor = threading.Thread(target=sample, daemon=True)
            monitor.start()
            begin = time.monotonic()
            try:
                count = process(client, file, meta, folder)
                save(
                    folder / "result.json",
                    dict(
                        count=count,
                        elapsed=time.monotonic() - begin,
                        peak_rss=peak[0],
                        peak_threads=peak[1],
                        sha256=meta["sha256"],
                    ),
                )
            except Exception as exc:
                save(folder / "failure.json", dict(stage="processing", kind=type(exc).__name__))
                print("Failed", folder.name, type(exc).__name__)
            finally:
                stop.set()
                monitor.join()


class Rating(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,40}$")
    pair: str
    scores: list[int] = Field(min_length=20, max_length=20)
    preferred: Literal["A", "B", "tie"]


class Boundary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    usable: bool


class Annotation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reviewer: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,40}$")
    bounds: list[Boundary] = Field(max_length=3)
    # Annotate cue index against the full-source aligned SRT, in milliseconds.
    onsets: dict[str, int]
    sampled: int = Field(gt=0)
    preserved: int = Field(ge=0)
    reversal: bool
    placeholder: bool


def report(root=OUTPUT):
    """Count independent annotations separately from ordinal blind preferences. Never authorize release."""
    reviewed = eligible = complete = sampled = preserved = 0
    errors, failures = [], []
    languages = {}
    categories = set()
    ids = set()
    for folder in sorted(root.iterdir()):
        if (
            not re.fullmatch("[a-f0-9]{32}", folder.name)
            or folder.is_symlink()
            or folder.resolve().parent != root.resolve()
        ):
            continue
        if not all(safe(folder / n, folder) for n in ("analysis.json", "result.json")):
            failures.append([folder.name, "incomplete run"])
            continue
        data = json.loads((folder / "analysis.json").read_text(encoding="utf8"))
        digest = data["sha256"]
        if digest in ids:
            failures.append([folder.name, "duplicate source, count one run only"])
            continue
        ids.add(digest)
        categories.add(data["category"])
        if data["accuracy"]:
            language = data.get("language", "unannotated")
            item = languages.setdefault(language, dict(errors=0, words=0))
            item["errors"] += data["accuracy"]["errors"]
            item["words"] += data["accuracy"]["reference_words"]
        else:
            failures.append([folder.name, "reference unavailable"])
        notes = folder / "annotations.json"
        if not safe(notes, folder):
            failures.append([folder.name, "missing annotations"])
            continue
        truth = json.loads(notes.read_text(encoding="utf8"))
        if truth.get("sha256") != digest or type(truth.get("eligible")) != bool:
            raise ValueError("Unmatched annotation")
        people = [Annotation.model_validate(r) for r in truth["reviews"]]
        if len({r.reviewer for r in people}) != len(people) or len(people) < 2:
            failures.append([folder.name, "two distinct annotation codes required"])
            continue
        reviewed += 1
        agreed = set(range(min(len(data["moments"]), 3)))
        for r in people:
            if (
                r.preserved > r.sampled
                or len(r.bounds) != min(len(data["moments"]), 3)
                or any(b.start >= b.end for b in r.bounds)
            ):
                raise ValueError("Invalid sample totals or candidate boundaries")
            agreed.intersection_update(i for i, b in enumerate(r.bounds) if b.usable)
            sampled += r.sampled
            preserved += r.preserved
            if r.reversal or r.placeholder:
                failures.append([folder.name, "context reversal or placeholder"])
            cues = data.get("cue_starts", [])
            for label, t in r.onsets.items():
                if t < 0 or not label.isdecimal() or not 1 <= int(label) <= len(cues):
                    raise ValueError("Invalid annotated source cue")
                errors.append(abs(cues[int(label) - 1] - t))
        if truth["eligible"]:
            eligible += 1
            if agreed:
                complete += 1
            else:
                failures.append([folder.name, "no agreed usable top-three moment"])
    votes = wins = paired = 0
    db = root / "reviews.sqlite"
    if safe(db, root):
        with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as c:
            rows = list(c.execute("SELECT code,source,variant,sequence,choice FROM reviews"))
        for source, variant in {(r[1], r[2]) for r in rows if r[1] in ids}:
            group = [r for r in rows if r[1] == source and r[2] == variant]
            if len({r[0] for r in group}) < 2:
                continue
            paired += 1
            for _, _, _, sequence, choice in group:
                votes += 1
                wins += int(choice != "tie" and json.loads(sequence)[int(choice == "B")] == variant)
    return dict(
        sources=len(ids),
        categories=len(categories),
        independently_annotated=reviewed,
        eligible=eligible,
        usable_top_three=complete / eligible if eligible else None,
        blind_pairs=paired,
        blind_votes=votes,
        revised_preference=wins / votes if votes else None,
        sampled_frames=sampled,
        preservation=preserved / sampled if sampled else None,
        onset_count=len(errors),
        p95_onset_ms=sorted(errors)[math.ceil(0.95 * len(errors)) - 1] if errors else None,
        wer={lang: dict(**r, rate=r["errors"] / r["words"]) for lang, r in languages.items()},
        failures=failures,
        release_authorized=False,
    )


def judge(root=OUTPUT):
    from starlette.middleware.trustedhost import TrustedHostMiddleware

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "testserver"])
    db = root / "reviews.sqlite"
    with sqlite3.connect(db) as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS reviews(code TEXT,source TEXT,variant TEXT,sequence TEXT,scores TEXT,choice TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(code,source,variant))"
        )
    choices = {}
    for file in root.glob("*/result.json"):
        folder = file.parent
        if (
            not re.fullmatch("[0-9a-f]{32}", folder.name)
            or folder.resolve().parent != root.resolve()
            or folder.is_symlink()
        ):
            continue
        if not safe(file, folder):
            continue
        info = json.loads(file.read_text())
        if info["count"] != len(CUTS) or not all(safe(folder / (name + ".mp4"), folder) for name in CUTS):
            continue
        for item in CUTS[1:]:
            choices[(info["sha256"], item)] = folder
    sessions = {}

    @app.get("/")
    def index():
        return HTMLResponse(Path(__file__).with_name("judge.html").read_text(encoding="utf8"))

    @app.get("/pair/{code}")
    def next_pair(code: str):
        if not re.fullmatch("[a-zA-Z0-9_-]{2,40}", code):
            raise HTTPException(422)
        with sqlite3.connect(db) as c:
            seen = set(c.execute("SELECT source,variant FROM reviews WHERE code=?", (code,)))
        remaining = list(set(choices) - seen)
        if not remaining:
            return dict(remaining=0)
        key = random.SystemRandom().choice(remaining)
        pair = uuid.uuid4().hex
        order = random.SystemRandom().sample([CUTS[0], key[1]], 2)
        sessions[pair] = (code, key, order)
        return dict(pair=pair, metrics=METRICS, remaining=len(remaining))

    @app.get("/film/{pair}/{slot}")
    def film(pair: str, slot: Literal["A", "B"]):
        if pair not in sessions:
            raise HTTPException(404)
        _, key, order = sessions[pair]
        path = choices[key] / (order[int(slot == "B")] + ".mp4")
        if not safe(path, choices[key]):
            raise HTTPException(404)
        return FileResponse(path, headers={"Cache-Control": "no-store"})

    @app.post("/rate")
    def rate(body: Rating, request: Request):
        if request.headers.get("origin") != "http://127.0.0.1:8765":
            raise HTTPException(403)
        if any(not 1 <= n <= 5 for n in body.scores):
            raise HTTPException(422)
        if body.pair not in sessions:
            raise HTTPException(409)
        owner, key, order = sessions[body.pair]
        if owner != body.code:
            raise HTTPException(403)
        try:
            with sqlite3.connect(db) as c:
                c.execute(
                    "INSERT INTO reviews(code,source,variant,sequence,scores,choice) VALUES (?,?,?,?,?,?)",
                    (owner, *key, json.dumps(order), json.dumps(body.scores), body.preferred),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409)
        sessions.pop(body.pair, None)
        return dict(saved=True)

    return app


if __name__ == "__main__":
    for folder in (INPUT, OUTPUT):
        folder.mkdir(exist_ok=True)
        if folder.is_symlink() or folder.resolve() != folder.absolute():
            raise ValueError("Unsafe benchmark root")
    command = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if command == "report":
        print(json.dumps(report(), indent=2))
    elif command == "judge":
        import uvicorn

        uvicorn.run(judge(), host="127.0.0.1", port=8765, access_log=False)
    elif command in ("scan", "run"):
        items = list(intake())
        print(len(items), "approved inputs")
        if command == "run":
            run(items)
    else:
        raise SystemExit("Use scan, run, report or judge")
