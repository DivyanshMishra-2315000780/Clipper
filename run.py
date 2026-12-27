"""Single-command launcher for ClipForge AI (checks env, initializes DB, starts FastAPI & React)."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
_CACHE = ROOT / "storage" / ".cache" / "huggingface"
_TMP = ROOT / "storage" / ".tmp"
_CACHE.mkdir(parents=True, exist_ok=True)
_TMP.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(_CACHE))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(_CACHE / "hub"))
os.environ["TMP"] = str(_TMP)
os.environ["TEMP"] = str(_TMP)


def check_runtime() -> None:
    print(f"[ClipForge AI] Python {sys.version.split()[0]} ({sys.executable})")
    node_bin = shutil.which("node")
    npm_bin = shutil.which("npm")
    print(f"[ClipForge AI] Node.js: {node_bin or 'NOT FOUND'}")
    print(f"[ClipForge AI] npm: {npm_bin or 'NOT FOUND'}")

    # Check FFmpeg
    from backend.utils.ffmpeg_helper import get_ffmpeg_bins

    ffmpeg_bin, ffprobe_bin = get_ffmpeg_bins()
    print(f"[ClipForge AI] FFmpeg: {ffmpeg_bin}")
    print(f"[ClipForge AI] FFprobe: {ffprobe_bin or 'fallback-cv2'}")


def main() -> None:
    os.chdir(ROOT)
    from backend.config import settings
    from backend.database import init_db

    # Create .env if missing
    env_file = ROOT / ".env"
    if not env_file.exists() and (ROOT / ".env.example").exists():
        shutil.copy2(ROOT / ".env.example", env_file)
        print("[ClipForge AI] Created .env from .env.example")

    dirs = settings.ensure_directories()
    init_db()
    print(f"[ClipForge AI] SQLite DB ready: {settings.db_file}")
    print(f"[ClipForge AI] Storage folders ready under: {dirs['root']}")

    check_runtime()

    procs: list[subprocess.Popen] = []

    # Start FastAPI backend + embedded worker queue
    backend_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        settings.backend_host,
        "--port",
        str(settings.backend_port),
    ]
    print(f"[ClipForge AI] Starting FastAPI backend on http://{settings.backend_host}:{settings.backend_port}")
    backend_proc = subprocess.Popen(backend_cmd, cwd=str(ROOT))
    procs.append(backend_proc)

    # Start React Vite dev server if Node is available and --prod not passed
    npm_bin = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    frontend_dir = ROOT / "frontend"
    use_vite = ("--prod" not in sys.argv) and npm_bin and (frontend_dir / "node_modules").exists()

    if use_vite:
        print(f"[ClipForge AI] Starting React dashboard on http://127.0.0.1:{settings.frontend_port}")
        fe_proc = subprocess.Popen([npm_bin, "run", "dev"], cwd=str(frontend_dir))
        procs.append(fe_proc)
        ui_url = f"http://127.0.0.1:{settings.frontend_port}"
    else:
        ui_url = f"http://{settings.backend_host}:{settings.backend_port}"

    print("\n============================================================")
    print("  ClipForge AI is running!")
    print(f"  Dashboard UI : {ui_url}")
    print(f"  REST API     : http://{settings.backend_host}:{settings.backend_port}/docs")
    print("  Press Ctrl+C or run stop.bat to stop all services.")
    print("============================================================\n")

    def shutdown(sig=None, frame=None):
        print("\n[ClipForge AI] Shutting down...")
        for p in procs:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
                else:
                    p.terminate()
            except Exception:
                pass
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        while True:
            for p in procs:
                if p.poll() is not None:
                    shutdown()
            time.sleep(1.0)
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    main()
