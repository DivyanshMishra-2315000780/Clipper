"""Read-only previews of reviewed workspace objects. No local library or host paths from the caller."""

import subprocess
import threading
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, Response
from fastapi.responses import FileResponse
from imageio_ffmpeg import get_ffmpeg_exe
from backend.tenant.archive import _verify_object

_capacity = threading.BoundedSemaphore(2)


@lru_cache(maxsize=64)
def _poster(path: Path):
    with _capacity:
        picture = subprocess.run(
            [
                get_ffmpeg_exe(),
                "-nostdin",
                "-v",
                "error",
                "-threads",
                "1",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                str(path),
                "-filter_threads",
                "1",
                "-an",
                "-frames:v",
                "1",
                "-vf",
                "scale=320:180:force_original_aspect_ratio=decrease",
                "-c:v",
                "mjpeg",
                "-threads",
                "1",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            capture_output=True,
            timeout=15,
            check=True,
        )
        if not picture.stdout.startswith(b"\xff\xd8"):
            raise ValueError("No picture")
        return picture.stdout


def reviewed_media(root, workspace, asset, poster):
    if root is None or not asset:
        raise HTTPException(404, "Preview unavailable")
    try:
        path = root.resolve(strict=True) / str(workspace) / asset["fingerprint"]
        if path.resolve(strict=True) != path:
            raise ValueError("Invalid object")
        _verify_object(path, asset["size_bytes"])
        if poster:
            return Response(_poster(path), media_type="image/jpeg")
        return FileResponse(path, media_type="video/mp4", headers={"Content-Disposition": "inline"})
    except (OSError, ValueError, subprocess.SubprocessError):
        raise HTTPException(404, "Preview unavailable") from None
