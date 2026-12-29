"""Pixel and timing checks with original solid fields, no production library."""
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from backend.database import db_session
from backend.main import app
from backend.services.composition import render_job
from backend.services.worker_queue import worker_queue
from backend.utils.ffmpeg_helper import probe_video, run_ffmpeg


@pytest.fixture
def edit(monkeypatch, tmp_path):
    monkeypatch.setattr(worker_queue, "start", lambda **kwargs: None)
    monkeypatch.setattr(worker_queue, "stop", lambda: None)
    with TestClient(app) as client:
        ids = []
        for color in ("red", "blue"):
            name = tmp_path / f"{color}.mp4"
            run_ffmpeg(["-f", "lavfi", "-i", f"color=c={color}:d=2:s=320x180:r=25",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:d=2", "-shortest", str(name)])
            response = client.post("/api/videos/upload", data={"auto_analyze": "false"},
                                   files={"files": (name.name, name.read_bytes(), "video/mp4")})
            assert response.is_success
            ids.append(client.get("/api/videos").json()[0]["id"])
        layer = dict(x=50., y=50., scale=1., angle=0., opacity=1.)
        text = dict(layer, font="Nirmala UI", size=74, color="#ffffff", y=80.)
        doc = dict(version=1, video=layer, captions=text, title=text, gain=.8, mute=False,
                   ratio="16:9", saturation=1., segments=[dict(start=0,end=800),dict(start=1250,end=1950)],
                   cues=[dict(text="सूर्य की रोशनी",start=0,end=700)],
                   overlay=dict(layer,source=ids[1],start=520,end=1200,scale=.35,angle=12.))
        yield client, "/api/edit/"+ids[0], doc


def test_round_trip_and_pixels(edit, tmp_path):
    client, url, doc = edit
    assert client.get(url+"/poster").content.startswith(b"\xff\xd8")
    assert client.get(url+"/poster?proxy=true").headers["content-type"] == "video/mp4"
    assert client.post(url+"?base=0",json=doc).json() == {"revision":1}
    assert client.post(url+"?base=0",json=doc).json() == {"revision":1}
    assert client.post(url+"?base=0",json=dict(doc,gain=.5)).status_code == 409
    assert client.post(url+"?base=1",json=dict(doc,gain=.5)).json() == {"revision":2}
    assert client.get(url+"?revision=1").json()["edit"]["cues"] == doc["cues"]
    assert client.get(url+"/1/export").status_code == 409
    job = client.post(url+"/1/render").json()["job"]
    with db_session() as db:
        target = db.execute("SELECT target_id FROM jobs WHERE id=?", (job,)).fetchone()[0]
    render_job(job,target,{},lambda *_:None)
    output = tmp_path/"out.mp4"
    output.write_bytes(client.get(url+"/1/export").content)
    info = probe_video(output)
    assert info["has_audio"] and abs(info["duration_seconds"]-1.5)<.08
    cap = cv2.VideoCapture(str(output))
    frames = []
    for ms in [200,900,1360]:
        cap.set(cv2.CAP_PROP_POS_MSEC,ms)
        ok,frame=cap.read()
        assert ok
        frames.append(frame)
    cap.release()
    assert [int(np.argmax(f[540,960])) for f in frames]==[2,0,2]
    assert frames[0][780:940,:,1].max()>210 and frames[-1][780:940,:,1].max()<32
    assert client.get(url+"/2/export").status_code == 409


def test_portrait_reframe_and_muted_track(edit, tmp_path):
    client, url, doc = edit
    doc.update(ratio="9:16", overlay=None, mute=True, cues=[], segments=[dict(start=100, end=600)])
    doc["video"].update(fill=True, anchor={"x": 90, "y": 50})
    assert client.post(url+"?base=0", json=doc).is_success
    assert client.get(url).json()["edit"]["video"]["anchor"]["x"] == 90
    render_job("test", url.split("/")[-1]+":1", {}, lambda *_: None)
    output = tmp_path / "portrait.mp4"
    output.write_bytes(client.get(url+"/1/export").content)
    assert not probe_video(output)["has_audio"]
    cap = cv2.VideoCapture(str(output))
    ok, frame = cap.read()
    cap.release()
    assert ok and frame.shape[:2] == (1920, 1080)
    assert frame[10, 540, 2] > 215 and frame[-10, 540, 2] > 215


def test_reject_invalid(edit):
    client,url,doc=edit
    for bad in [dict(gain=5),dict(overlay=dict(doc["overlay"],source="../x")),
                dict(cues=[dict(text="{x}",start=0,end=500)]),dict(segments=[dict(start=50,end=3000)]),
                dict(cues=doc["cues"]*2),dict(extra="unexpected")]:
        assert client.post(url+"?base=0",json=dict(doc,**bad)).status_code==422
    assert client.get(url).json()["history"]==[]
