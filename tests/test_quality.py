"""Isolated fixture admission, blinded rating contracts and multilingual edit checks."""

import hashlib
import json
import shutil
from fastapi.testclient import TestClient
import pytest
from backend.database import db_session
from backend.config import settings
from backend.services import director, sequence, compositor, subtitle_engine, composition
from tools import quality
from test_composition import edit


@pytest.mark.parametrize("line", ["The plane turns", "पहली उड़ान", "पहली flight आज"])
def test_alignment(line):
    words = [dict(word=t, start=i + 0.2, end=i + 0.8) for i, t in enumerate(line.split())]
    cue = next(director.phrases([dict(words=words)]))
    assert cue["start"] == 200
    assert cue["text"] == line
    assert all(w["origin"] == "model" for w in cue["words"])
    assert cue["words"][1]["start"] == 1000
    spaced = [dict(w, end=w["end"] - 0.1) for w in words]
    assert len(list(director.phrases([dict(words=spaced)]))) == len(words)
    seg = dict(start=1, end=4, text=line)
    assert not list(director.phrases([seg]))
    units = subtitle_engine._extract_words_for_range([seg], 0, 4)
    assert len(units) == 1 and units[0]["phrase"] and units[0]["word"] == line
    assert quality.wer(line, line)["wer"] == 0
    for key in quality.CUTS:
        doc = quality.variant("test", dict(start=0, length=5000), [cue], key)
        assert doc.duration == 5000


def test_admit_and_review(tmp_path):
    path = tmp_path / "asset.mp4"
    path.write_bytes(b"engineering fixture")
    manifest = dict(
        file=path.name,
        category=quality.CATEGORIES[0],
        rights_evidence="test only",
        authorized_local_edit_and_review=True,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    side = tmp_path / "manifest.json"
    for patch in (
        dict(file="../bad.mp4"),
        dict(authorized_local_edit_and_review=False),
        dict(sha256="1" * 64),
        {},
    ):
        side.write_text(json.dumps(dict(manifest, **patch)))
        if patch:
            with pytest.raises(ValueError):
                list(quality.intake(tmp_path))
        else:
            assert len(list(quality.intake(tmp_path))) == 1
    folder = tmp_path / ("a" * 32)
    folder.mkdir()
    with TestClient(quality.judge(tmp_path)) as c:
        assert c.get("/pair/unit").json() == dict(remaining=0)
    for name in quality.CUTS:
        (folder / (name + ".mp4")).write_bytes(b"unit-test")
    quality.save(folder / "result.json", dict(sha256=manifest["sha256"], count=5))
    with TestClient(quality.judge(tmp_path)) as c:
        first = c.get("/pair/unit").json()
        assert first["remaining"] == 4 and "control" not in str(first)
        pair = first["pair"]
        assert c.get("/film/" + pair + "/A").content == b"unit-test"
        assert c.get("/film/unknown/B").status_code == 404
        payload = dict(code="unit", pair=pair, scores=[1] * 20, preferred="tie")
        assert c.post("/rate", json=payload).status_code == 403
        c.headers["origin"] = "http://127.0.0.1:8765"
        assert c.post("/rate", json=dict(payload, scores=[0] * 20)).status_code == 422
        assert c.post("/rate", json=dict(payload, code="other")).status_code == 403
        assert c.post("/rate", json=payload).is_success
        assert c.post("/rate", json=payload).status_code == 409
        assert c.get("/pair/unit").json()["remaining"] == 3
        assert c.get("/pair/other").json()["remaining"] == 4


def test_plans():
    lines = [
        dict(
            start=0,
            end=12,
            speaker="Speaker 1",
            text="Why does this plane turn? Because the pilot moves the controls to adjust the direction of flight.",
        )
    ]
    h = dict(start_time=0, end_time=12)
    assert not director.analyze(lines, [dict(h, hard_rejected=True)], [], 13)
    assert not director.analyze([], [h], [], 13)
    plans = director.analyze(lines, [h, h], [], 13)
    assert len(plans) == 1 and plans[0]["length"] == 12000
    assert "Question" in plans[0]["reason"]


def test_catalog_and_review(edit):
    c, url, doc = edit
    key = url.rsplit("/", 1)[1]
    base = "/api/assembly/"
    assert c.get(base + key + "/alignment").json() == []
    assert c.get(base + key + "/plans").json() == []
    assert c.put(base + "preferences/home", json=dict(order=["Upcoming"], wide=["Upcoming"])).is_success
    assert c.get(base + "preferences/home").json()["wide"] == ["Upcoming"]
    file, _ = composition.source(key)
    assert (
        c.post(base + key + "/fingerprint").json()["digest"] == hashlib.sha256(file.read_bytes()).hexdigest()
    )
    path = base + "library/label"
    assert c.post(path, json=dict(ids=[key, "missing"], label="not saved")).status_code == 404
    catalog = base + "library/catalog"
    assert not c.get(catalog).json()[key]["label"]
    assert c.post(path, json=dict(ids=[key], label="first")).json()[key]["label"] == "first"
    short = settings.ensure_directories()["clips"] / "render.mp4"
    shutil.copyfile(file, short)
    with db_session() as db:
        db.execute(
            """INSERT INTO clips(id,video_id,cycle_id,clip_index,title,start_time,end_time,duration,edited_clip_path,created_at,updated_at)
                      VALUES('short',?,'cycle',0,'test',0,2,2,?,'now','now')""",
            (key, str(short)),
        )
    for action in ("thumbnail", "approve", "reject"):
        assert c.post(base + "review/short?action=" + action + "&ms=500").is_success
    with db_session() as db:
        assert db.execute("SELECT count(*) FROM clip_opinions").fetchone()[0] == 2
        assert db.execute("SELECT status FROM clips").fetchone()[0] == "pending"
    assert c.get(catalog).json()[key]["generated"] == 1


@pytest.mark.parametrize(
    "style", ["cut", "dissolve", "black", "white", "left", "right", "zoom", "reveal", "blur", "whip"]
)
def test_transition_saves_and_renders(style):
    data = dict(
        version=2,
        ratio="1:1",
        tracks=[
            dict(
                kind="graphic",
                id="tr",
                name="test",
                clips=[
                    dict(
                        id="graphic",
                        start=0,
                        length=900,
                        transition=style,
                        fadeIn=400 if style != "cut" else 0,
                    )
                ],
            )
        ],
    )
    project = sequence.Sequence.model_validate_json(sequence.Sequence.model_validate(data).model_dump_json())
    scene = compositor.Scene(project, {})
    assert scene.draw(500).max() == 255
    assert scene.draw(200).shape == (1080, 1080, 3)
