"""Evidence extracted from an analyzed local source. No generative or delivery calls."""

import json
import re
from collections import Counter

from backend.database import db_session
from backend.services.sequence import Clip, Word


def phrases(segments):
    """Keep observed timestamps only. Split on turns, pauses, length and punctuation."""
    group, last = [], -1

    def cue():
        start, end = group[0][0], group[-1][1]
        words = [Word(text=w, start=a - start, end=b - start, origin="model") for a, b, w in group]
        return dict(
            start=start,
            length=max(50, end - start),
            text=" ".join(w.text for w in words),
            words=[w.model_dump() for w in words],
        )

    for seg in segments:
        for w in seg.get("words") or []:
            token = str(w.get("word") or "").strip()
            try:
                a, b = [round(1000 * float(w[k])) for k in ("start", "end")]
                Word(text=token, start=a, end=b)
            except (KeyError, ValueError, TypeError, OverflowError):
                continue
            if a < last or b <= a or len(token.split()) != 1:
                continue
            if group and (
                len(group) >= 6
                or a - last > 450
                or b - group[0][0] > 2800
                or sum(len(p[2]) + 1 for p in group) + len(token) > 38
            ):
                yield cue()
                group = []
            group.append((a, b, token))
            last = b
            if token.endswith((".", "?", "!", "।")):
                yield cue()
                group = []
        if group:
            yield cue()
            group = []


def analyze(segments, highlights, scenes, duration):
    """Local editorial heuristics with source quotes, not a prediction of audience response."""
    result, used, themes = [], [], []

    def terms(text):
        return [
            s
            for s in re.split(r"[\s,.?!।]+", text.casefold())
            if len(s) > 3
            and s
            not in {"this", "that", "they", "then", "with", "from", "will", "your", "have", "would", "about"}
        ]

    freq = Counter(w for s in segments for w in set(terms(s["text"])))
    for h in highlights:
        if h.get("hard_rejected") or h.get("rejection_reasons"):
            continue
        a, b = h["start_time"], h["end_time"]
        if a < 0 or b > duration + 0.01 or b - a < 5:
            continue
        lines = [s for s in segments if s["start"] >= a - 0.01 and s["end"] <= b + 0.01]
        if not lines:
            continue
        first, last = lines[0], lines[-1]
        text = " ".join(s["text"] for s in lines)
        if len(text.split()) < 14 or not text.strip().endswith((".", "?", "!", "।")):
            continue
        if first["start"] - a > 1 or b - last["end"] > 1:
            continue
        if any(min(b, y) - max(a, x) > 0.32 * min(y - x, b - a) for x, y in used):
            continue
        counts = Counter(terms(text))
        theme = set(counts)
        if not theme or any(len(theme & old) / len(theme | old) > 0.55 for old in themes):
            continue
        topics = sorted(theme, key=lambda t: (-counts[t] / freq[t], t))[:4]
        prior = next((s["text"] for s in reversed(segments) if s["end"] <= a), "Opening of recording")
        speakers = sorted({s["speaker"] for s in lines if s.get("speaker")})
        shots = [s for s in scenes if s["start_time"] < b and s["end_time"] > a]
        risks = []
        if any(s.get("uncertain") for s in lines):
            risks.append("Review uncertain speech")
        if len(speakers) > 1:
            risks.append("Confirm tentative speaker turns")
        if not shots:
            risks.append("Visual evidence unavailable")
        if not all(s.get("words") for s in lines):
            risks.append("Word timing incomplete")
        evidence = []
        for tag, pattern in (
            ("Question", r"\?|\bwhy\b|कैसे|क्यों"),
            ("Explanation", r"because|example|step|उदाहरण|इसलिए"),
            ("Emphatic language", r"!|amazing|surprise|कमाल"),
            ("Humor marker", r"laugh|joke|हँस|मजाक"),
        ):
            line = next((s for s in lines if re.search(pattern, s["text"], re.I)), None)
            if line:
                evidence.append(f"{tag} at {line['start']:.2f}s")
        if not evidence and not h.get("reason"):
            continue
        if shots:
            active = max(shots, key=lambda s: s["motion_score"] or 0)
            evidence.append(f"Highest sampled movement in scene starting {active['start_time']:.2f}s")
        start = round(a * 1000)
        length = min(round(b * 1000), int(duration * 1000)) - start
        Clip(id="suggestion", start=0, length=length, offset=start)
        result.append(
            dict(
                start=start,
                length=length,
                opening=first["text"],
                context=prior,
                ending=last["text"],
                reason=f"{a:.2f}–{b:.2f}s · " + (" · ".join(evidence) or h["reason"]),
                themes=", ".join(topics),
                speakers=", ".join(speakers) or "Unassigned",
                shots=(
                    "Hold both speakers through the answer"
                    if len(speakers) > 1
                    else "Retain source framing through payoff"
                ),
                framing=(
                    "Fit, preserve edges"
                    if any(s.get("face_count", 0) != 1 for s in shots) or not shots
                    else "Check vertical crop on face"
                ),
                captions="Word accents" if all(s.get("words") for s in lines) else "Phrase only",
                inserts="Consider a cleared illustration of " + topics[0],
                audio="Compare speech preset against original",
                graphics="Topic label after opening",
                density="Cut on speaker changes" if len(speakers) > 1 else "One continuous shot",
                risks=" · ".join(risks) or "Verify context and rights",
                work=f"{(length*24+999)//1000} frames at 24 fps",
            )
        )
        used.append((a, b))
        themes.append(theme)
        if len(result) >= 8:
            break
    return result


def evidence(key, alignment=False):
    with db_session() as db:
        t = db.execute(
            "SELECT engine_used,segments_json FROM transcripts WHERE video_id=?", (key,)
        ).fetchone()
        if not t or t["engine_used"] != "faster-whisper":
            return []
        segments = json.loads(t["segments_json"])
        if alignment:
            return list(phrases(segments))
        v = db.execute("SELECT duration_seconds,status FROM videos WHERE id=?", (key,)).fetchone()
        if not v or v["status"] != "analyzed":
            return []
        rows = lambda sql: [dict(r) for r in db.execute(sql, (key,)).fetchall()]
        return analyze(
            segments,
            rows("SELECT * FROM highlights WHERE video_id=? ORDER BY ai_score DESC,start_time"),
            rows("SELECT * FROM scenes WHERE video_id=? ORDER BY start_time"),
            v["duration_seconds"],
        )
