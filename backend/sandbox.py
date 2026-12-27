"""Run the existing local API against a fresh private development library."""
import os
from pathlib import Path
import tempfile


def configure_sandbox(root: Path) -> Path:
    from dotenv import dotenv_values

    # Do not load the project's .env or inherit its credentials. Use a fresh
    # directory even on subsequent launches to avoid replaying old jobs.
    defaults = dotenv_values(root / ".env.example", interpolate=False)
    for name in defaults:
        os.environ.pop(name, None)
    parent = root / ".tmp"
    parent.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="sandbox-", dir=parent))
    local_model = root / "storage" / "models" / "faster-whisper-tiny"
    os.environ.update(
        CLIPPER_ENV_FILE=str(directory / ".env"),
        STORAGE_ROOT=str(directory / "media"),
        DATABASE_PATH=str(directory / "sandbox.db"),
        HF_HOME=str(directory / "hf"),
        HUGGINGFACE_HUB_CACHE=str(directory / "hf" / "hub"),
        HF_HUB_OFFLINE="1",
        WHISPER_MODEL=str(local_model) if (local_model / "model.bin").is_file() else "tiny",
        ALLOW_YOUTUBE_DOWNLOADS="false",
    )
    return directory


if __name__ == "__main__":
    import uvicorn

    location = configure_sandbox(Path(__file__).resolve().parents[1])
    print(f"Fresh development library at {location}", flush=True)
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, access_log=False)
