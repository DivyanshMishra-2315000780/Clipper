"""One compositor for still inspection and full-rate rendered playback."""

from __future__ import annotations
from functools import lru_cache
import math
from pathlib import Path
import subprocess as sp
import tempfile
import av
import cv2
import numpy as np

from backend import resources
from backend.utils.ffmpeg_helper import get_ffmpeg_bins, escape_ffmpeg_filter_path
from backend.services import mix
from backend.services.composition import SIZES


class Reader:
    """Monotone decode with one lookahead. Select the last presentation timestamp at or before t."""

    def __init__(self, path, offset):
        self.file = av.open(str(path))
        self.stream = self.file.streams.video[0]
        self.stream.codec_context.thread_count = 1
        self.base = self.stream.start_time or 0
        if offset:
            self.file.seek(self.base + int(offset / 1000 / self.stream.time_base), stream=self.stream)
        self.frames = self.file.decode(self.stream)
        self.pending = next(self.frames)
        self.last = None

    def read(self, t):
        while self.pending is not None:
            p = self.pending
            if self.last is not None and (p.pts - self.base) * float(self.stream.time_base) * 1000 > t + 0.01:
                break
            self.last = p
            self.pending = next(self.frames, None)
        return self.last.to_ndarray(format="bgr24")


def color(hexcode):
    return tuple(bytes.fromhex(hexcode[1:])[::-1])


@lru_cache(maxsize=24)
def text_image(text, font, size, spacing, ink, width):
    """Rasterize only plain text plus server-authored per-word color commands with libass."""
    height = min(1100, max(300, size * 6))
    width = int(width * 0.94) // 2 * 2
    bgr = bytes(color(ink)).hex()
    script = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},&H00{bgr},&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,{spacing},0,1,3,1,5,12,12,10,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{text}
"""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "label.ass"
        f.write_text(script, encoding="utf-8")
        ff, _ = get_ffmpeg_bins()
        data = sp.check_output(
            [
                ff,
                "-loglevel",
                "error",
                "-filter_threads",
                "1",
                "-f",
                "lavfi",
                "-i",
                f"color=black@0:s={width}x{height},format=bgra",
                "-vf",
                f"ass='{escape_ffmpeg_filter_path(f)}':alpha=1",
                "-frames:v",
                "1",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgra",
                "pipe:1",
            ],
            stderr=sp.PIPE,
            timeout=15,
        )
    image = np.frombuffer(data, np.uint8).reshape(height, width, 4)
    x, y, w, h = cv2.boundingRect(image[:, :, 3])
    if not w or y == 0 or y + h == height:
        raise ValueError("Caption does not fit. Shorten the phrase.")
    return image[y : y + h, x : x + w].copy()


def title(c, t, width):
    text = c.text
    if c.words and c.emphasis != "none":

        def part(w):
            active = w.start <= t < w.end if c.emphasis == "word" else t >= w.start
            if not active:
                return w.text
            return "{\\1c&H" + bytes(color(w.color)).hex() + "&}" + w.text + "{\\r}"

        text = " ".join(part(w) for w in c.words)
    lines = [text_image(line, c.font, c.size, c.spacing, c.color, width) for line in text.split("\n")]
    if len(lines) == 1:
        return lines[0]
    total = sum(line.shape[0] for line in lines) + c.lineGap * (len(lines) - 1)
    w = max(line.shape[1] for line in lines)
    result = np.zeros((total, w, 4), np.uint8)
    y = 0
    for line in lines:
        h, n = line.shape[:2]
        x = (w - n) // 2
        result[y : y + h, x : x + n] = line
        y += h + c.lineGap
    return result


def grade(a, sat):
    if sat == 1:
        return a
    gray = cv2.cvtColor(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    return cv2.addWeighted(a, sat, gray, 1 - sat, 0)


class Scene:
    def __init__(self, project, files):
        self.project = project
        self.width, self.height = SIZES[project.ratio]
        self.files = files
        self.readers = {}
        self.clips = [(tr, c) for tr in project.tracks if tr.kind != "audio" and tr.visible for c in tr.clips]

    def close(self):
        for r in self.readers.values():
            r.file.close()
        self.readers.clear()

    def draw(self, ms):
        W, H = self.width, self.height
        output = np.zeros((H, W, 3), np.uint8)
        used = set()
        for tr, c in self.clips:
            t = ms - c.start
            if not 0 <= t < c.length:
                continue
            val = lambda name: c.value(name, t)
            x, y = W * val("x") / 100, H * val("y") / 100
            scale, alpha = val("scale"), val("opacity")
            blur = val("blur")
            entry = c.transition
            p = min(1, t / c.fadeIn) if c.fadeIn else 1
            if entry in ("dissolve", "cut"):
                alpha *= p
            if entry in ("black", "white") and p < 1:
                output.fill(255 if entry == "white" else 0)
                alpha *= p
            if entry in ("left", "right", "whip"):
                x += W * (1 - p) ** (2 if entry == "whip" else 1) * (-1 if entry == "left" else 1)
            if entry == "zoom":
                scale *= 0.55 + 0.45 * p * p * (3 - 2 * p)
            if entry in ("blur", "whip"):
                blur += 18 * (1 - p)
            if c.fadeOut:
                alpha *= min(1, (c.length - t) / c.fadeOut)
            exact_fill = tr.kind == "video" and c.fill and scale == 1
            if tr.kind == "video":
                used.add(c.id)
                if c.id not in self.readers:
                    self.readers[c.id] = Reader(self.files[c.source], c.offset + t * c.speed)
                img = self.readers[c.id].read(c.offset + t * c.speed)
                h, w = img.shape[:2]
                if c.fill:
                    cw, ch = round(min(w, h * W / H)), round(min(h, w * H / W))
                    left, top = round((w - cw) * val("cropX") / 100), round((h - ch) * val("cropY") / 100)
                    img = img[top : top + ch, left : left + cw]
                scale *= min(W / img.shape[1], H / img.shape[0])
                img = grade(img, tr.saturation * val("saturation"))
            elif tr.kind == "text":
                img = title(c, t, W)
            else:
                img = np.zeros(
                    (240 if c.shape != "bar" else 64, 240 if c.shape == "circle" else 620, 4), np.uint8
                )
                ink = (*color(c.color), 255)
                if c.shape == "circle":
                    cv2.circle(img, (120, 120), 115, ink, -1)
                else:
                    cv2.rectangle(
                        img,
                        (5, 5),
                        (img.shape[1] - 6, img.shape[0] - 6),
                        ink,
                        10 if c.shape == "frame" else -1,
                    )
            h, w = img.shape[:2]
            angle = val("angle")
            if (
                angle == 0
                and alpha == 1
                and img.shape[2] == 3
                and x == W / 2
                and y == H / 2
                and not blur
                and (entry != "reveal" or p == 1)
                # A rounded crop can differ by half a source pixel. At 3x zoom this
                # otherwise creates unfilled edge pixels and a full-frame alpha pass.
                and (exact_fill or (abs(scale * w - W) < 1 and abs(scale * h - H) < 1))
            ):
                output = cv2.resize(img, (W, H))
                continue
            matrix = cv2.getRotationMatrix2D((w / 2, h / 2), -angle, scale)
            matrix[:, 2] += (x - w / 2, y - h / 2)
            corners = cv2.transform(np.array([[[0.0, 0.0], [w, 0], [0, h], [w, h]]]), matrix)[0]
            a, b = np.maximum(0, np.floor(corners.min(0)).astype(int))
            r, d = np.minimum((W, H), np.ceil(corners.max(0)).astype(int))
            if entry == "reveal":
                r = min(r, round(W * p))
            if a >= r or b >= d:
                continue
            matrix[:, 2] -= (a, b)
            if img.shape[2] == 3:
                img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
            layer = cv2.warpAffine(img, matrix, (int(r - a), int(d - b)))
            if blur > 0.2:
                layer = cv2.blur(layer, (1 + 2 * round(blur),) * 2)
            mask = layer[:, :, 3:4].astype(np.float32) * (alpha / 255)
            part = output[b:d, a:r]
            part[:] = layer[:, :, :3] * mask + part * (1 - mask)
        for old in set(self.readers) - used:
            self.readers.pop(old).file.close()
        return grade(output, self.project.saturation)


def render(project, files, has_audio, dest, progress):
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        progress(3, "Mixing audio")
        raw = mix.build_mix(project, files, has_audio, folder)
        video = folder / "picture.mp4"
        scene = Scene(project, files)
        ff, _ = get_ffmpeg_bins()
        count = math.ceil(project.duration * project.fps / 1000)
        with resources.capacity() as policy:
            n = policy.effective()[0]
            cmd = [
                ff,
                "-loglevel",
                "error",
                "-f",
                "rawvideo",
                "-s",
                f"{scene.width}x{scene.height}",
                "-pix_fmt",
                "bgr24",
                "-r",
                str(project.fps),
                "-i",
                "pipe:0",
                "-filter_threads",
                "2",
                "-vf",
                "scale=out_color_matrix=bt709,format=yuv420p",
                "-colorspace",
                "bt709",
                "-c:v",
                "libx264",
                "-threads",
                str(n),
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-pix_fmt",
                "yuv420p",
                str(video),
            ]
            process = sp.Popen(cmd, stdin=sp.PIPE, stderr=sp.DEVNULL, creationflags=resources.flags(policy))
            try:
                for i in range(count):
                    if not i % project.fps:
                        progress(10 + 80 * i / count, f"Composing frame {i+1} of {count}")
                    process.stdin.write(scene.draw(i * 1000 / project.fps).tobytes())
                process.stdin.close()
                if process.wait(timeout=90):
                    raise RuntimeError("Picture encoder stopped")
            finally:
                scene.close()
                if process.poll() is None:
                    process.kill()
                process.wait()
        progress(93, "Checking sound and duration")
        mix.finish(project, raw, video, dest)
        qc = mix.measure(dest)
        if (
            abs(float(qc["video"]["duration"]) * 1000 - project.duration) > 80
            or bool(raw) != bool(qc["audio"])
            or qc.get("start_delta_ms", 0) > 80
            or qc.get("duration_delta_ms", 0) > 80
        ):
            raise ValueError("A/V duration check failed")
        return qc
