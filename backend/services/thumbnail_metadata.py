"""Thumbnail Studio & Platform-Specific Metadata Generation Engine."""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from backend.config import settings
from backend.utils.llm_client import llm_client
from backend.utils.vision_helper import detect_faces_in_frame


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\impact.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\NirmalaB.ttf" if bold else r"C:\Windows\Fonts\Nirmala.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def extract_best_frame(video_path: Path, start_time: float, end_time: float) -> Optional[np.ndarray]:
    """Sample frames in the clip range and pick sharpest frame with faces/high visual clarity."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    span = max(1.0, end_time - start_time)
    sample_times = [start_time + span * r for r in (0.15, 0.35, 0.55, 0.75, 0.88)]
    best_frame: Optional[np.ndarray] = None
    best_score = -1.0

    for t in sample_times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(np.mean(gray))
        faces = detect_faces_in_frame(frame)
        face_bonus = len(faces) * 180.0
        exposure_penalty = 0.0 if 45.0 <= brightness <= 215.0 else -100.0
        score = min(sharpness, 600.0) + face_bonus + exposure_penalty
        if score > best_score:
            best_score = score
            best_frame = frame

    cap.release()
    return best_frame


def _try_ai_thumbnail_image(prompt: str, out_path: Path, size: str = "1024x1792") -> bool:
    provider = (settings.thumbnail_provider or "frame_studio").lower()
    if provider == "openai" and settings.openai_api_key:
        try:
            with httpx.Client(timeout=45) as client:
                resp = client.post(
                    f"{settings.openai_base_url.rstrip('/')}/images/generations",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={"model": "dall-e-3", "prompt": prompt, "n": 1, "size": size, "response_format": "b64_json"},
                )
                if resp.status_code == 200:
                    import base64

                    b64 = resp.json()["data"][0]["b64_json"]
                    out_path.write_bytes(base64.b64decode(b64))
                    return True
        except Exception:
            return False
    return False


def generate_thumbnail(
    item_id: str,
    video_path: Path,
    start_time: float,
    end_time: float,
    cover_text: str,
    category: str = "podcast",
    aspect: str = "9:16",
) -> Path:
    """Create a sharp, truthful thumbnail using AI image generation (if configured) or OpenCV+PIL Frame Studio."""
    dirs = settings.ensure_directories()
    out_path = dirs["thumbnails"] / f"{item_id}_thumb.jpg"

    target_w, target_h = (1080, 1920) if aspect == "9:16" else (1280, 720)
    ai_size = "1024x1792" if aspect == "9:16" else "1792x1024"

    if settings.thumbnail_provider == "openai" and settings.openai_api_key:
        ok = _try_ai_thumbnail_image(
            f"Clean, authentic YouTube thumbnail illustration representing: {cover_text}. Category: {category}. No misleading clickbait.",
            out_path,
            size=ai_size,
        )
        if ok and out_path.exists():
            return out_path

    frame = extract_best_frame(video_path, start_time, end_time)
    if frame is not None:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(rgb)
    else:
        img = Image.new("RGB", (target_w, target_h), color=(18, 24, 38))

    # Smart center crop & resize to target aspect
    src_w, src_h = img.size
    target_ratio = target_w / target_h
    src_ratio = src_w / max(1, src_h)
    if src_ratio > target_ratio:
        new_w = int(src_h * target_ratio)
        left = (src_w - new_w) // 2
        img = img.crop((left, 0, left + new_w, src_h))
    else:
        new_h = int(src_w / target_ratio)
        top = max(0, (src_h - new_h) // 3)
        img = img.crop((0, top, src_w, min(src_h, top + new_h)))

    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    # Dark cinematic gradient overlay at bottom & top for readable typography
    overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw_ov = ImageDraw.Draw(overlay)
    for y in range(target_h):
        frac = y / target_h
        if frac > 0.55:
            alpha = int(min(215, ((frac - 0.55) / 0.45) * 215))
            draw_ov.line([(0, y), (target_w, y)], fill=(8, 12, 22, alpha))
        elif frac < 0.16:
            alpha = int(min(130, ((0.16 - frac) / 0.16) * 130))
            draw_ov.line([(0, y), (target_w, y)], fill=(8, 12, 22, alpha))

    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    # Category pill badge
    pill_font = _load_font(34 if aspect == "9:16" else 28, bold=True)
    badge_text = category.replace("_", " ").upper()
    draw.rounded_rectangle([(60, 64), (60 + len(badge_text) * 22 + 44, 124)], radius=18, fill=(245, 158, 11))
    draw.text((82, 74), badge_text, font=pill_font, fill=(15, 23, 42))

    # Bold high-contrast cover text
    clean_cover = (cover_text or "HIGHLIGHT").upper().strip()
    wrap_width = 16 if aspect == "9:16" else 24
    lines = textwrap.wrap(clean_cover, width=wrap_width)[:3]
    font_sz = 88 if aspect == "9:16" else 74
    title_font = _load_font(font_sz, bold=True)

    y_start = int(target_h * (0.64 if aspect == "9:16" else 0.58))
    for i, line in enumerate(lines):
        y = y_start + i * (font_sz + 14)
        color = (255, 214, 10) if i == 0 else (248, 250, 252)
        # Drop shadow + outline
        for dx, dy in [(-4, -4), (4, -4), (-4, 4), (4, 4), (0, 6)]:
            draw.text((64 + dx, y + dy), line, font=title_font, fill=(0, 0, 0))
        draw.text((64, y), line, font=title_font, fill=color)

    img.save(str(out_path), quality=92)
    return out_path


def generate_clip_metadata(
    title_seed: str,
    transcript: str,
    category: str,
    editing_style: str,
    language: str = "en",
) -> Dict[str, Any]:
    """Generate 3 title alternatives, catchy caption, description, hashtags, keywords, cover text, and platform metadata."""
    # Try configured LLM first
    if llm_client.is_external_configured():
        llm_res = llm_client.complete_json(
            system_prompt=(
                "Generate accurate, non-clickbait metadata for a short-form video clip based strictly on its transcript. "
                "Return JSON with keys: title_alternatives (array of 3 strings), caption (string), description (string), "
                "hashtags (array of 6-8 tags with #), keywords (array of 6-10 keywords), cover_text (max 5 words), "
                "platform_metadata (object with youtube_shorts, instagram_reels, tiktok, snapchat_spotlight objects)."
            ),
            user_prompt=(
                f"Seed title: {title_seed}\nCategory: {category}\nStyle: {editing_style}\n"
                f"Language: {language}\nTranscript:\n{transcript[:1800]}"
            ),
        )
        if isinstance(llm_res, dict) and isinstance(llm_res.get("title_alternatives"), list):
            return llm_res

    # Rich local NLP metadata generator grounded strictly in transcript
    words = re.findall(r"[A-Za-z]{4,}", transcript.lower())
    stop = {"that", "this", "with", "from", "have", "they", "what", "when", "your", "about", "there", "their", "would", "could", "just", "like", "know", "really", "actually"}
    freq: Dict[str, int] = {}
    for w in words:
        if w not in stop:
            freq[w] = freq.get(w, 0) + 1
    top_kws = [k for k, _ in sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:7]]
    cat_label = category.replace("_", " ").title()

    clean_seed = title_seed.strip().rstrip(".")
    alt1 = clean_seed[:70]
    alt2 = f"Why {clean_seed[0].lower() + clean_seed[1:]}" if len(clean_seed) > 10 and not clean_seed.lower().startswith("why") else f"{cat_label}: {clean_seed[:52]}"
    alt3 = f"{clean_seed[:52]} ({editing_style.replace('_', ' ').title()})"

    title_alternatives = [alt1, alt2[:78], alt3[:78]]
    cover_words = [w for w in clean_seed.split()[:5]]
    cover_text = " ".join(cover_words).upper() or cat_label.upper()

    base_tags = [f"#{re.sub(r'[^a-zA-Z0-9]', '', category.replace('_moment', '')) or 'Highlight'}"]
    for kw in top_kws[:5]:
        base_tags.append(f"#{kw}")
    hashtags = list(dict.fromkeys(base_tags + ["#ClipForgeAI", "#Shorts", "#Reels"]))[:8]

    snippet = transcript[:220].strip()
    if len(transcript) > 220:
        snippet = snippet.rsplit(" ", 1)[0] + "..."

    caption = f"{alt1} — {snippet[:110]}"
    description = f"{alt1}\n\nKey takeaway from this {cat_label.lower()} segment:\n\"{snippet}\"\n\n{' '.join(hashtags)}"

    return {
        "title_alternatives": title_alternatives,
        "caption": caption,
        "description": description,
        "hashtags": hashtags,
        "keywords": list(dict.fromkeys([cat_label.lower(), editing_style] + top_kws))[:10],
        "cover_text": cover_text,
        "platform_metadata": {
            "youtube_shorts": {
                "title": f"{alt1[:85]} #Shorts",
                "description": description,
                "tags": top_kws[:6] + ["shorts"],
            },
            "instagram_reels": {
                "caption": f"{caption}\n.\n.\n{' '.join(hashtags)}",
                "share_to_feed": True,
            },
            "tiktok": {
                "title": f"{alt1[:90]} {' '.join(hashtags[:4])}",
                "privacy_level": "PUBLIC_TO_EVERYONE",
            },
            "snapchat_spotlight": {
                "title": alt1[:60],
                "hashtags": hashtags[:5],
                "export_ready_note": "Optimized 9:16 MP4 ready for Snapchat Spotlight upload",
            },
        },
    }
