from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.database import init_db
from backend.main import app
from backend.services import video_analysis


@pytest.fixture
def client():
    with TestClient(app) as session:
        yield session


def test_private_files_and_config(client, monkeypatch):
    root = config.settings.storage_dir
    assert root != config.PROJECT_ROOT / "storage"
    (root / ".secret_key").write_bytes(b"test-only")
    for path in ("root/.secret_key", "root/test.db", "logs/app.log", "models/model.bin"):
        assert client.get("/api/media/" + path).status_code == 404

    headers = {"Origin": "https://unrelated.invalid", "Access-Control-Request-Method": "PUT"}
    assert client.options("/api/settings", headers=headers).status_code == 400
    headers["Origin"] = "http://127.0.0.1:5173"
    assert client.options("/api/settings", headers=headers).status_code == 200
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-marker")
    assert "test-only-marker" not in client.get("/api/settings").text
    for key in ("DATABASE_PATH", "STORAGE_ROOT", "TOKEN_ENCRYPTION_KEY", "ALLOW_YOUTUBE_DOWNLOADS"):
        res = client.put("/api/settings", json={"env_updates": {key: "unsafe"}})
        assert res.status_code == 422
    assert not config.ENV_PATH.exists()


def test_no_provider_download_by_default(client):
    response = client.post("/api/videos/youtube/import", json={
        "url": "https://www.youtube.com/watch?v=aaaaaaaaaaa", "confirm_reuse_permission": True,
    })
    assert response.status_code == 403
    assert client.get("/api/jobs").json() == []


def test_incomplete_and_corrupt_uploads_never_promoted(client):
    base = "/api/videos/upload"
    bad = client.post(base, files={"files": ("empty.mp4", b"invalid", "video/mp4")})
    assert bad.status_code == 400
    base += "/chunked"
    body = {"filename": "small.mp4", "total_size": 6, "chunk_size": 4}
    assert client.post(base + "/init", json=dict(body, chunk_size=0)).status_code == 422
    uid = client.post(base + "/init", json=body).json()["upload_id"]
    url = f"{base}/{uid}"

    def send(index, data):
        return client.post(url + "/chunk", data={"chunk_index": index}, files={"chunk": ("part", data)})

    for index, data in [(-1, b"abcd"), (2, b"abcd"), (0, b"abc"), (1, b"abc")]:
        assert send(index, data).status_code == 422
    assert send(1, b"ef").status_code == 200
    assert client.post(url + "/complete").status_code == 409
    assert send(1, b"ef").json()["received_chunks"] == [1]
    assert send(0, b"abcd").json()["received_chunks"] == [0, 1]
    assert client.post(url + "/complete").status_code == 422
    assert client.get(url + "/status").json()["status"] == "in_progress"
    assert client.get("/api/videos").json() == []
    assert client.get("/api/jobs").json() == []


def test_missing_model_cannot_invent_transcript(monkeypatch):
    init_db()
    audio = config.settings.ensure_directories()["audio"] / "fixture.wav"
    audio.write_bytes(bytes(8192))

    def unavailable():
        raise FileNotFoundError("missing weights")

    monkeypatch.setattr(video_analysis, "_get_whisper_model", unavailable)
    with pytest.raises(RuntimeError, match="Speech model unavailable"):
        video_analysis._transcribe_chunked(Path("fixture.mp4"), "fixture", 90, "en", 60)
    assert not list(config.settings.ensure_directories()["transcripts"].iterdir())
