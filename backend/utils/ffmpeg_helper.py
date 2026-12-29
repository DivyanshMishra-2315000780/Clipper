"""FFmpeg and FFprobe discovery, media probing, audio extraction, and filter utilities."""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np


_FFMPEG_BIN: Optional[str] = None
_FFPROBE_BIN: Optional[str] = None


def get_ffmpeg_bins() -> Tuple[str, Optional[str]]:
    """Locate working ffmpeg and ffprobe executables on Windows/POSIX."""
    global _FFMPEG_BIN, _FFPROBE_BIN
    if _FFMPEG_BIN:
        return _FFMPEG_BIN, _FFPROBE_BIN

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")

    if not ffmpeg_path:
        try:
            import imageio_ffmpeg

            ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass

    if not ffmpeg_path or not ffprobe_path:
        # Only use static_ffmpeg if already extracted locally (avoid blocking startup on slow GitHub downloads)
        try:
            import static_ffmpeg.run as sf_run

            plat_dir = Path(sf_run.get_platform_dir())
            if (plat_dir / "installed.crumb").exists():
                f_bin, p_bin = sf_run.get_or_fetch_platform_executables_else_raise()
                ffmpeg_path = ffmpeg_path or f_bin
                ffprobe_path = ffprobe_path or p_bin
        except Exception:
            pass

    if not ffmpeg_path:
        for candidate in [
            r"C:\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            r"C:\Program Files\BlueStacks_nxt\ffmpeg.exe",
        ]:
            if os.path.exists(candidate):
                ffmpeg_path = candidate
                break

    if not ffprobe_path and ffmpeg_path:
        sibling = str(Path(ffmpeg_path).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe"))
        if os.path.exists(sibling):
            ffprobe_path = sibling

    if not ffmpeg_path:
        raise RuntimeError(
            "FFmpeg executable not found. Install FFmpeg or static-ffmpeg in the Python environment."
        )

    _FFMPEG_BIN = ffmpeg_path
    _FFPROBE_BIN = ffprobe_path
    return _FFMPEG_BIN, _FFPROBE_BIN


def escape_ffmpeg_filter_path(path: str | Path) -> str:
    """Escape a Windows or POSIX file path for FFmpeg filter arguments (like ass=... or subtitles=...)."""
    s = str(Path(path).resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def run_ffmpeg(args: List[str], timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    ffmpeg_bin, _ = get_ffmpeg_bins()
    from backend.resources import capacity, bounded, flags
    with capacity() as policy:
        cmd = [ffmpeg_bin, "-hide_banner", "-y", *bounded(args, policy)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, creationflags=flags(policy))
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg failed ({proc.returncode}): {proc.stderr[-1500:]}")
    return proc


def probe_video(file_path: str | Path) -> Dict[str, Any]:
    """Extract duration, resolution, fps, audio presence, and size."""
    if not str(file_path or "").strip():
        raise FileNotFoundError("Video file path is empty.")
    p = Path(file_path)
    if not p.is_file():
        raise FileNotFoundError(f"Video file not found: {file_path}")

    size_bytes = p.stat().st_size
    _, ffprobe_bin = get_ffmpeg_bins()
    info: Dict[str, Any] = {
        "duration_seconds": 0.0,
        "width": 0,
        "height": 0,
        "fps": 30.0,
        "has_audio": False,
        "format": p.suffix.lstrip(".").lower(),
        "file_size_bytes": size_bytes,
    }

    if ffprobe_bin:
        try:
            proc = subprocess.run(
                [
                    ffprobe_bin,
                    "-v",
                    "quiet",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(p),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                data = json.loads(proc.stdout)
                fmt = data.get("format", {})
                info["duration_seconds"] = float(fmt.get("duration") or 0.0)
                for st in data.get("streams", []):
                    if st.get("codec_type") == "video" and info["width"] == 0:
                        info["width"] = int(st.get("width") or 0)
                        info["height"] = int(st.get("height") or 0)
                        r_fps = st.get("r_frame_rate") or "30/1"
                        if "/" in r_fps:
                            num, den = r_fps.split("/", 1)
                            if float(den) > 0:
                                info["fps"] = round(float(num) / float(den), 3)
                    elif st.get("codec_type") == "audio":
                        info["has_audio"] = True
                if info["duration_seconds"] > 0:
                    return info
        except Exception:
            pass

    # Fallback via OpenCV + ffmpeg -i stderr inspection (accurate audio & duration detection without ffprobe)
    ffmpeg_bin, _ = get_ffmpeg_bins()
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-i", str(p)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        stderr = proc.stderr or ""
        if "Audio:" in stderr:
            info["has_audio"] = True
        m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
        if m_dur:
            info["duration_seconds"] = round(
                int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3)),
                3,
            )
    except Exception:
        pass

    cap = cv2.VideoCapture(str(p))
    if cap.isOpened():
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        info["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        info["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        info["fps"] = round(float(fps), 3)
        if info["duration_seconds"] <= 0 and fps > 0 and frames > 0:
            info["duration_seconds"] = round(float(frames / fps), 3)
        cap.release()

    return info


def extract_audio_wav(
    video_path: str | Path,
    wav_path: str | Path,
    start: Optional[float] = None,
    duration: Optional[float] = None,
    sample_rate: int = 16000,
) -> Path:
    """Extract mono PCM WAV audio from video for speech transcription."""
    out = Path(wav_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    args: List[str] = []
    if start is not None and start > 0:
        args.extend(["-ss", f"{start:.3f}"])
    args.extend(["-i", str(video_path)])
    if duration is not None and duration > 0:
        args.extend(["-t", f"{duration:.3f}"])
    args.extend(["-vn", "-acodec", "pcm_s16le", "-ar", str(sample_rate), "-ac", "1", str(out)])
    run_ffmpeg(args)
    return out


def detect_silences(
    media_path: str | Path,
    noise_db: float = -34.0,
    min_duration: float = 0.65,
) -> List[Tuple[float, float]]:
    """Detect silence intervals [(start, end), ...] using FFmpeg silencedetect."""
    ffmpeg_bin, _ = get_ffmpeg_bins()
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-i",
        str(media_path),
        "-af",
        f"silencedetect=noise={noise_db}dB:d={min_duration}",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    silences: List[Tuple[float, float]] = []
    cur_start: Optional[float] = None
    for line in proc.stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            cur_start = float(m_start.group(1))
        m_end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if m_end and cur_start is not None:
            silences.append((cur_start, float(m_end.group(1))))
            cur_start = None
    return silences


def synthesize_ambient_bed(output_wav: str | Path, duration: float = 30.0, sample_rate: int = 44100) -> Path:
    """Create a subtle, non-intrusive warm ambient lo-fi chord bed WAV locally."""
    out = Path(output_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(int(duration * sample_rate), sample_rate)
    t = np.linspace(0.0, duration, n_samples, endpoint=False, dtype=np.float32)

    # Soft Cmaj9 / Am9 pad harmonics
    freqs = [130.81, 196.00, 246.94, 293.66]
    wave_arr = np.zeros_like(t)
    for idx, f in enumerate(freqs):
        lfo = 0.7 + 0.3 * np.sin(2.0 * math.pi * (0.12 + idx * 0.03) * t)
        wave_arr += (0.18 / len(freqs)) * lfo * np.sin(2.0 * math.pi * f * t)

    # Gentle fade in/out
    fade = min(int(1.5 * sample_rate), n_samples // 4)
    if fade > 0:
        wave_arr[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        wave_arr[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)

    pcm = np.clip(wave_arr * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out


def synthesize_whoosh_sfx(output_wav: str | Path, duration: float = 0.45, sample_rate: int = 44100) -> Path:
    """Create a clean soft whoosh transition sound effect WAV locally."""
    out = Path(output_wav)
    out.parent.mkdir(parents=True, exist_ok=True)
    n_samples = int(duration * sample_rate)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, n_samples).astype(np.float32)
    # Simple moving-average smoothing + bell envelope
    kernel = np.ones(45, dtype=np.float32) / 45.0
    filtered = np.convolve(noise, kernel, mode="same")
    t = np.linspace(0.0, 1.0, n_samples, dtype=np.float32)
    env = np.sin(math.pi * t) ** 2
    pcm = np.clip(filtered * env * 0.35 * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out
