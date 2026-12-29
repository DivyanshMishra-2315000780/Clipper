"""Bounded stereo mix, source offsets in ms and 48 kHz output."""

import json
import re
import shutil
import tempfile
import subprocess
import numpy as np
from backend.utils.ffmpeg_helper import get_ffmpeg_bins, run_ffmpeg
from backend import resources


def peaks(file, start, length, bins):
    """A bounded source tile, never the entire decoded program."""
    ff, _ = get_ffmpeg_bins()
    with resources.capacity() as budget, tempfile.TemporaryFile() as buffer:
        args = [
            "-ss",
            str(start / 1000),
            "-i",
            str(file),
            "-t",
            str(length / 1000),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "8000",
            "-f",
            "s16le",
            "pipe:1",
        ]
        p = subprocess.run(
            [ff, "-nostdin", "-loglevel", "error", *resources.bounded(args, budget)],
            stdout=buffer,
            stderr=subprocess.DEVNULL,
            creationflags=resources.flags(budget),
            timeout=120,
        )
        if p.returncode or not buffer.tell():
            return []
        buffer.seek(0)
        result = []
        for i in range(bins):
            count = length * 8 * (i + 1) // bins - length * 8 * i // bins
            samples = np.frombuffer(buffer.read(count * 2), dtype="<i2")
            result.append(round(float(np.abs(samples.astype(np.int32)).max(initial=0)) / 32768, 4))
        return result


def build_mix(project, files, has_audio, folder):
    tracks = [t for t in project.tracks if t.kind in ("video", "audio")]
    solo = any(t.solo for t in tracks)
    items = [
        (t, c) for t in tracks for c in t.clips if has_audio[c.source] and not t.mute and (not solo or t.solo)
    ]
    if not items:
        return None
    required = (sum(c.length for _, c in items) + project.duration * 2) * 384
    if required > min(8 * 1024**3, shutil.disk_usage(folder).free // 2):
        raise ValueError("Insufficient mix scratch space")
    layers = []
    try:
        for i, (tr, c) in enumerate(items):
            target = folder / f"{i}.pcm"
            filters = [f"atempo={c.speed}"]
            if tr.dialogue:
                filters += ["highpass=f=85", "equalizer=f=3100:t=h:w=1100:g=2"]
            if tr.denoise:
                filters.append(f"afftdn=nr={tr.denoise}:nf=-35")
            if tr.bass:
                filters.append(f"bass=g={tr.bass}")
            if tr.treble:
                filters.append(f"treble=g={tr.treble}")
            if tr.compress:
                filters.append("acompressor=threshold=0.12:ratio=3:attack=15:release=150")
            run_ffmpeg(
                [
                    "-ss",
                    str(c.offset / 1000),
                    "-t",
                    str(c.length * c.speed / 1000),
                    "-i",
                    str(files[c.source]),
                    "-vn",
                    "-af",
                    ",".join(filters),
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-f",
                    "f32le",
                    str(target),
                ]
            )
            layers.append((tr, c, np.memmap(target, dtype="<f4", mode="r").reshape(-1, 2)))
        raw = folder / "mix.pcm"
        attenuation = 1.0
        with raw.open("wb") as out:
            for start in range(0, project.duration * 48, 960):
                n = min(960, project.duration * 48 - start)
                voice, bed, other = [np.zeros((n, 2), dtype="<f4") for _ in range(3)]
                for tr, c, pcm in layers:
                    a = max(0, c.start * 48 - start)
                    b = min(n, (c.start + c.length) * 48 - start, c.start * 48 + len(pcm) - start)
                    if a >= b:
                        continue
                    i = start + a - c.start * 48
                    times = (np.arange(b - a) + i) / 48
                    gain = np.full(b - a, c.value("gain", 0) * tr.volume, dtype=float)
                    if c.keys.get("gain"):
                        knots = sorted(
                            set(
                                [
                                    *np.arange(times[0], times[-1], 2),
                                    times[-1],
                                    *(k.at for k in c.keys["gain"] if times[0] < k.at < times[-1]),
                                ]
                            )
                        )
                        gain = tr.volume * np.interp(times, knots, [c.value("gain", t) for t in knots])
                    if c.fadeIn:
                        gain *= np.minimum(1, times / c.fadeIn)
                    if c.fadeOut:
                        gain *= np.minimum(1, (c.length - times) / c.fadeOut)
                    buf = voice if tr.dialogue else bed if tr.duck else other
                    buf[a:b] += pcm[i : i + b - a] * gain[:, None]
                goal = 0.28 if np.mean(voice * voice) > 0.0003 else 1.0
                end = attenuation + (goal - attenuation) * (0.45 if goal < attenuation else 0.065)
                out.write(
                    (other + voice + bed * np.linspace(attenuation, end, n, dtype="<f4")[:, None]).tobytes()
                )
                attenuation = end
        return raw
    finally:
        for _, _, pcm in layers:
            pcm._mmap.close()


def finish(project, audio, video, dest):
    args = ["-i", str(video)]
    if audio:
        filters = []
        if project.normalize:
            filters += ["loudnorm=I=-14:LRA=11:TP=-1.8", "aresample=48000"]
        if project.limit:
            filters.append("alimiter=limit=0.8:level=false:latency=true")
        args += ["-f", "f32le", "-ac", "2", "-ar", "48000", "-i", str(audio), "-c:a", "aac", "-b:a", "192k"]
        if filters:
            args += ["-af", ",".join(filters)]
    run_ffmpeg([*args, "-c:v", "copy", "-movflags", "+faststart", str(dest)])


def measure(file):
    ff, probe = get_ffmpeg_bins()
    if not probe:
        raise RuntimeError("FFprobe required for export checks")
    report = json.loads(
        subprocess.check_output(
            [
                probe,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,duration,start_time,width,height,sample_rate",
                "-of",
                "json",
                str(file),
            ],
            timeout=20,
        )
    )
    streams = {s["codec_type"]: s for s in report["streams"]}
    qc = dict(video=streams["video"], audio=streams.get("audio"))
    if "audio" in streams:
        delta = lambda k: round(abs(float(streams["video"][k]) - float(streams["audio"][k])) * 1000, 2)
        qc.update(start_delta_ms=delta("start_time"), duration_delta_ms=delta("duration"))
        m = run_ffmpeg(
            ["-i", str(file), "-vn", "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-"]
        )
        for key, pattern in [("lufs", r"I:\s*(-?[\d.]+) LUFS"), ("peak_dbtp", r"Peak:\s*(-?[\d.]+) dBFS")]:
            match = re.findall(pattern, m.stderr)
            qc[key] = float(match[-1]) if match else None
        qc["speech_target"] = bool(
            qc["lufs"] is not None
            and -16 <= qc["lufs"] <= -12
            and qc["peak_dbtp"] is not None
            and qc["peak_dbtp"] <= -1
        )
    return qc
