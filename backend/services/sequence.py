"""Validated source timeline v2. All ranges are half-open integer milliseconds."""

from __future__ import annotations
import hashlib
import json
from typing import Literal, TYPE_CHECKING
from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from backend.services.composition import Composition


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


LIMITS = dict(
    x=(-100, 200),
    y=(-100, 200),
    scale=(0.05, 5),
    angle=(-360, 360),
    opacity=(0, 1),
    cropX=(0, 100),
    cropY=(0, 100),
    gain=(0, 3),
    saturation=(0, 2),
    blur=(0, 24),
)
DEFAULT = dict(x=50, y=50, scale=1, angle=0, opacity=1, cropX=50, cropY=50, gain=1, saturation=1, blur=0)


class Key(Strict):
    at: int = Field(ge=0)
    value: float
    ease: Literal["linear", "in", "out", "in-out", "hold", "bezier"] = "linear"
    curve: list[float] = Field(default_factory=lambda: [0.25, 0.1, 0.25, 1], min_length=4, max_length=4)

    def fraction(self, p):
        if self.ease == "hold":
            return 0.0
        if self.ease == "in":
            return p * p
        if self.ease == "out":
            return p * (2 - p)
        if self.ease == "in-out":
            return p * p * (3 - 2 * p)
        if self.ease != "bezier":
            return p
        a, b, c, d = self.curve

        def cubic(t, l, r):
            return 3 * t * (1 - t) ** 2 * l + 3 * t * t * (1 - t) * r + t**3

        low, high = 0.0, 1.0
        for _ in range(18):
            mid = (low + high) / 2
            if cubic(mid, a, c) < p:
                low = mid
            else:
                high = mid
        return cubic((low + high) / 2, b, d)


class Word(Strict):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=100, pattern=r"^[^{}\\\x00-\x1f]+$")
    color: str = Field(default="#ffdb56", pattern="^#[0-9a-fA-F]{6}$")
    origin: Literal["manual", "model"] = "manual"


class Clip(Strict):
    id: str = Field(pattern="^[a-zA-Z0-9_-]{1,64}$")
    start: int = Field(ge=0)
    length: int = Field(ge=50, le=3600000)
    source: str | None = Field(default=None, pattern="^[a-zA-Z0-9_-]{1,96}$")
    offset: int = Field(default=0, ge=0)
    speed: float = Field(default=1, ge=0.5, le=2)
    group: str = Field(default="", max_length=64)
    fill: bool = False
    text: str = Field(default="", max_length=320, pattern=r"^[^{}\\\x00-\x09\x0b-\x1f]*$")
    font: Literal["Arial", "Georgia", "Nirmala UI"] = "Arial"
    size: int = Field(default=64, ge=14, le=200)
    spacing: int = Field(default=0, ge=0, le=15)
    lineGap: int = Field(default=10, ge=0, le=120)
    color: str = Field(default="#ffffff", pattern="^#[0-9a-fA-F]{6}$")
    shape: Literal["bar", "circle", "frame"] = "bar"
    values: dict[str, float] = Field(default_factory=dict, max_length=10)
    keys: dict[str, list[Key]] = Field(default_factory=dict, max_length=10)
    words: list[Word] = Field(default_factory=list, max_length=64)
    emphasis: Literal["none", "word", "karaoke"] = "word"
    fadeIn: int = Field(default=0, ge=0)
    fadeOut: int = Field(default=0, ge=0)
    transition: Literal[
        "cut", "dissolve", "black", "white", "left", "right", "zoom", "reveal", "blur", "whip"
    ] = "cut"

    @model_validator(mode="after")
    def check(self):
        if "\n" in self.text and (
            self.words or self.text.count("\n") > 3 or any(not line.strip() for line in self.text.split("\n"))
        ):
            raise ValueError("Use up to four non-empty lines for plain text")
        if self.fadeIn + self.fadeOut > self.length:
            raise ValueError("Transition exceeds clip handles")
        if self.transition != "cut" and self.fadeIn == 0:
            raise ValueError("Choose an entrance duration")
        for name in set(self.keys) | set(self.values):
            if name not in LIMITS:
                raise ValueError("Unknown property")
            lo, hi = LIMITS[name]
            if not lo <= self.values.get(name, DEFAULT[name]) <= hi:
                raise ValueError("Property outside limits")
            last = -1
            for k in self.keys.get(name, []):
                if (
                    not last < k.at <= self.length
                    or not lo <= k.value <= hi
                    or any(not 0 <= v <= 1 for v in k.curve)
                ):
                    raise ValueError("Check keyframe time, order, curve and value")
                last = k.at
            if len(self.keys.get(name, [])) > 96:
                raise ValueError("96 keys per property")
        last = 0
        for w in self.words:
            if not last <= w.start < w.end <= self.length:
                raise ValueError("Word times must be ordered within the cue")
            last = w.end
        if self.words and " ".join(w.text for w in self.words) != " ".join(self.text.split()):
            raise ValueError("Word text must match the corrected caption")
        return self

    def value(self, name, t):
        frames = self.keys.get(name)
        if not frames:
            return self.values.get(name, DEFAULT[name])
        if t <= frames[0].at:
            return frames[0].value
        for a, b in zip(frames, frames[1:]):
            if t < b.at:
                return a.value + (b.value - a.value) * a.fraction((t - a.at) / (b.at - a.at))
        return frames[-1].value


class Track(Strict):
    id: str = Field(pattern="^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=70)
    kind: Literal["video", "audio", "text", "graphic"]
    clips: list[Clip] = Field(max_length=1200)
    locked: bool = False
    visible: bool = True
    mute: bool = False
    solo: bool = False
    volume: float = Field(default=1, ge=0, le=2)
    saturation: float = Field(default=1, ge=0, le=2)
    dialogue: bool = False
    denoise: int = Field(default=0, ge=0, le=30)
    bass: float = Field(default=0, ge=-12, le=12)
    treble: float = Field(default=0, ge=-12, le=12)
    compress: bool = False
    duck: bool = False


class Sequence(Strict):
    version: Literal[2]
    ratio: Literal["16:9", "9:16", "1:1"]
    fps: Literal[24, 25, 30] = 24
    tracks: list[Track] = Field(min_length=1, max_length=32)
    saturation: float = Field(default=1, ge=0, le=2)
    normalize: bool = False
    limit: bool = True

    def decision_digest(self):
        payload = json.dumps(
            self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        return hashlib.sha256(payload).hexdigest()

    @property
    def duration(self):
        return max((c.start + c.length for track in self.tracks for c in track.clips), default=0)

    @model_validator(mode="after")
    def check(self):
        ids = set()
        events = []
        sources = 0

        def unique(v):
            if v in ids:
                raise ValueError("Duplicate ID")
            ids.add(v)

        for tr in self.tracks:
            unique(tr.id)
            for c in tr.clips:
                unique(c.id)
                if (tr.kind in ("video", "audio")) != bool(c.source):
                    raise ValueError("Incorrect clip source")
                if tr.kind == "text" and not c.text.strip():
                    raise ValueError("Missing caption text")
                if c.source:
                    sources += 1
                events.extend([(c.start, 1), (c.start + c.length, -1)])
        if not 50 <= self.duration <= 3600000 or len(events) > 3000 or sources > 128:
            raise ValueError("Timeline requires 50 ms to 60 min, up to 128 media and 1500 total clips")
        depth = 0
        for _, delta in sorted(events):
            depth += delta
            if depth > 16:
                raise ValueError("16 concurrent layers maximum")
        return self


def migrate(key: str, original: Composition) -> Sequence:
    """Copy without mutating the legacy revision. Retain global motion across segments."""
    rows = []

    def add(label, kind, layer, items, mute=False):
        clips = []
        for i, (start, n, kw) in enumerate(items):
            fields = {k: getattr(layer, k) for k in ("x", "y", "scale", "angle", "opacity")}
            if kind == "video":
                fields.update(cropX=layer.anchor.x, cropY=layer.anchor.y)
                kw.update(fill=layer.fill)
            else:
                kw.update(font=layer.font, color=layer.color, size=layer.size)
                if layer.animation == "fade":
                    kw.update(fadeIn=min(160, n), transition="dissolve")
            keys = {}
            if layer.finish:
                for p in ("x", "y"):
                    v = fields[p]
                    keys[p] = [
                        Key(at=t, value=v + (getattr(layer.finish, p) - v) * (start + t) / original.length)
                        for t in (0, n)
                    ]
            if kind == "text" and layer.animation == "pop":
                keys["scale"] = [Key(at=0, value=0.75 * layer.scale), Key(at=min(n, 150), value=layer.scale)]
            clips.append(Clip(id=label + str(i), start=start, length=n, values=fields, keys=keys, **kw))
        if clips:
            rows.append(
                Track(
                    id=label,
                    name=label,
                    kind=kind,
                    visible=layer.visible,
                    locked=layer.locked,
                    mute=mute,
                    volume=original.gain if label == "Main" else 1,
                    clips=clips,
                )
            )

    start = 0
    items = []
    for cut in original.segments:
        n = cut.end - cut.start
        items.append((start, n, dict(source=key, offset=cut.start)))
        start += n
    add("Main", "video", original.video, items, original.mute)
    b = original.overlay
    if b:
        add("Insert", "video", b, [(b.start, b.end - b.start, dict(source=b.source))], True)
    if original.graphic:
        c = original.graphic
        add("Title", "text", original.title, [(c.start, c.end - c.start, dict(text=c.text))])
    add(
        "Captions",
        "text",
        original.captions,
        [(c.start, c.end - c.start, dict(text=c.text)) for c in original.cues],
    )
    rows[0].saturation = original.saturation
    return Sequence(version=2, ratio=original.ratio, tracks=rows)
