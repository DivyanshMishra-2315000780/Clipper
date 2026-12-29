"""Real two-source composites. No fixture is used as editorial certification."""

import io
import cv2
import numpy as np
import pytest
from pydantic import ValidationError
from backend.services import cutting_room
from backend.services.sequence import Key, Sequence, Clip
from test_composition import edit


def document(ids):
    def row(name, kind, clip, **kw):
        return dict(
            id=name, name=name, kind=kind, clips=[dict(id=name + "1", start=0, length=1800, **clip)], **kw
        )

    main = row("source", "video", dict(source=ids[0]), mute=True)
    insert = row(
        "inset",
        "video",
        dict(
            source=ids[1],
            values={"scale": 0.33},
            keys={"x": [dict(at=0, value=20, ease="bezier"), dict(at=1200, value=70)]},
            transition="dissolve",
            fadeIn=350,
        ),
        mute=True,
    )
    words = row(
        "text",
        "text",
        dict(
            text="पहली उड़ान",
            font="Nirmala UI",
            values={"y": 79},
            words=[dict(text="पहली", start=0, end=610), dict(text="उड़ान", start=700, end=1540)],
        ),
    )
    audio = row("audio", "audio", dict(source=ids[0], fadeIn=100, fadeOut=100), dialogue=True)
    second = row("secondary", "audio", dict(source=ids[1], speed=0.8), duck=True)
    return dict(version=2, ratio="16:9", tracks=[main, insert, words, audio, second])


def test_sequence_export(edit, tmp_path):
    client, legacy, doc = edit
    key = legacy.split("/")[-1]
    url = "/api/assembly/" + key
    assert client.post(legacy + "?base=0", json=doc).is_success
    migrated = client.get(url + "/migration").json()
    assert len(migrated["tracks"]) == 3
    assert client.post(url + "?base=0", json=migrated).is_success
    update = document([key, doc["overlay"]["source"]])
    assert client.post(url + "?base=0", json=update).status_code == 409
    assert client.post(url + "?base=1", json=update).json()["revision"] == 2
    assert client.get(url + "?revision=1").json()["edit"] == migrated
    assert client.get(url).json()["edit"]["tracks"][1]["clips"][0]["keys"]["x"][0]["ease"] == "bezier"
    qc = cutting_room.render_job("test", key + ":2", {}, lambda *_: None)
    assert qc["duration_delta_ms"] <= 80 and qc["audio"]["sample_rate"] == "48000"
    dest = tmp_path / "render.mp4"
    dest.write_bytes(client.get(url + "/2/film").content)
    stream = cv2.VideoCapture(str(dest))
    for ms in (0, 500, 1250):
        stream.set(cv2.CAP_PROP_POS_FRAMES, ms * 24 // 1000)
        ok, frame = stream.read()
        assert ok
        r = client.post(url + "/still?ms=" + str(ms), json=update)
        assert r.status_code == 200
        still = cv2.imdecode(np.frombuffer(r.content, np.uint8), 1)
        assert still.shape == frame.shape and cv2.absdiff(frame, still).mean() < 6
        assert np.max(frame[750:970, :, 1]) > 130
        assert (int(frame[540, 1580, 0]) > 160) == (ms == 1250)
    stream.release()
    assert len(client.get(url + "/peaks?start=0&length=1300").json()) == 360
    assert client.put("/api/system/media-budget", json={"mode": "responsive"}).json()["effective"][0] <= 2
    assert client.put("/api/system/media-budget", json={"mode": "custom", "parallel": 15}).status_code == 422


def test_interpolation_and_handles():
    for ease in ["linear", "in", "out", "hold", "in-out", "bezier"]:
        c = Clip(
            id="a",
            start=0,
            length=1200000,
            keys={"x": [Key(at=0, value=0, ease=ease), Key(at=1000, value=100)]},
        )
        assert c.value("x", 0) == 0 and c.value("x", 1000) == 100
        assert 0 <= c.value("x", 500) <= 100
        if ease == "hold":
            assert c.value("x", 999) == 0
    with pytest.raises(ValidationError):
        Clip(id="b", start=0, length=100, fadeIn=110)
    with pytest.raises(ValidationError):
        Clip(id="b", start=0, length=100, values={"angle": 800})


def test_match_and_transition_export(edit, tmp_path):
    from backend.services import compositor

    client, legacy, old = edit
    key = legacy.split("/")[-1]
    url = "/api/assembly/" + key
    other = old["overlay"]["source"]
    main = dict(
        kind="video",
        id="a",
        name="Source",
        mute=True,
        clips=[
            dict(id="a0", start=0, length=1000, source=key, fill=True),
            dict(id="a1", start=1000, length=1000, source=other, fill=True),
        ],
    )
    project = dict(version=2, ratio="9:16", tracks=[main])
    r = client.post(url + "/match?part=a1", json=project)
    assert r.is_success and r.json()["tested"] == 9
    assert client.post(url + "/match?part=a0", json=project).status_code == 422
    # Full-bleed portrait crop must reach the left and right edges.
    frame = client.post(url + "/still?ms=0", json=project)
    arr = cv2.imdecode(np.frombuffer(frame.content, np.uint8), 1)
    assert arr.shape == (1920, 1080, 3)
    assert min(arr[:, 0, 2].mean(), arr[:, -1, 2].mean()) > 240
    caption = Clip(id="cap", text="Blue sky\nपहली उड़ान", font="Nirmala UI", length=500, start=0)
    image = compositor.title(caption, 0, 1080)
    caption.lineGap += 20
    assert compositor.title(caption, 0, 1080).shape[0] == image.shape[0] + 20

    modes = ["cut", "black", "white", "left", "right", "whip", "reveal", "blur", "zoom", "dissolve"]
    layer = dict(
        kind="graphic",
        name="Cards",
        id="cards",
        clips=[
            dict(
                id=f"part{i}",
                shape="frame",
                start=500 * i,
                length=500,
                transition=m,
                fadeIn=0 if m == "cut" else 375,
                color="#abcdff",
            )
            for i, m in enumerate(modes)
        ],
    )
    project = dict(version=2, ratio="1:1", tracks=[layer])
    assert client.post(url + "?base=0", json=project).is_success
    saved = client.get(url).json()["edit"]
    assert [p["transition"] for p in saved["tracks"][0]["clips"]] == modes
    cutting_room.render_job("test", key + ":1", {}, lambda *_: None)
    dest = tmp_path / "entries.mp4"
    dest.write_bytes(client.get(url + "/1/film").content)
    cap = cv2.VideoCapture(str(dest))
    for i in range(len(modes)):
        ms = i * 500 + 125
        cap.set(cv2.CAP_PROP_POS_FRAMES, ms * 24 // 1000)
        ok, frame = cap.read()
        assert ok
        still = client.post(url + "/still?ms=" + str(ms), json=saved)
        png = cv2.imdecode(np.frombuffer(still.content, np.uint8), 1)
        assert cv2.absdiff(png, frame).mean() < 4
    cap.release()
