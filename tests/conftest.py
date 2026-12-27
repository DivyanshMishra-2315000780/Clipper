"""Isolate storage and configuration before importing the application."""
import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
    if line and not line.startswith("#") and "=" in line:
        os.environ.pop(line.partition("=")[0], None)

# Keep even collection-time imports away from developer storage and credentials.
sandbox = Path(tempfile.mkdtemp(prefix="clipper-tests-"))
os.environ.update(
    CLIPPER_ENV_FILE=str(sandbox / ".env"),
    STORAGE_ROOT=str(sandbox / "storage"),
    DATABASE_PATH=str(sandbox / "test.db"),
    HF_HUB_OFFLINE="1",
    HF_HOME=str(sandbox / "hf"),
    HUGGINGFACE_HUB_CACHE=str(sandbox / "hf" / "hub"),
)


@pytest.fixture(autouse=True)
def isolate_app(tmp_path, monkeypatch):
    from backend import config

    assert config.ENV_PATH == sandbox / ".env", "Application loaded before test isolation"
    monkeypatch.setattr(config.settings, "storage_root", str(tmp_path / "storage"))
    monkeypatch.setattr(config.settings, "database_path", str(tmp_path / "test.db"))
    for key in ("TMP", "TEMP"):
        monkeypatch.setenv(key, str(tmp_path))
