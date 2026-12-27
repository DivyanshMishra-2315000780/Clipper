"""YouTube URL rights verification, metadata fetching, and Comment Intelligence engine."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from backend.config import settings
from backend.database import db_session, log_activity, utc_now_iso

YOUTUBE_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?v=|shorts/|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
TIMESTAMP_RE = re.compile(r"\b(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)\b")

POSITIVE_COMMENT_WORDS = {
    "best", "fire", "goat", "insane", "amazing", "love", "hilarious", "funny",
    "clip", "short", "shorts", "viral", "gold", "real", "truth", "facts", "genius",
    "underrated", "favorite", "favourite", "legendary", "crazy", "goosebumps", "wow",
}
NEGATIVE_COMMENT_WORDS = {
    "boring", "skip", "fake", "clickbait", "worst", "cringe", "waste", "bad", "hate",
}


def extract_youtube_id(url: str) -> Optional[str]:
    m = YOUTUBE_ID_RE.search(url or "")
    return m.group(1) if m else None


def parse_timestamp_seconds(match: re.Match[str]) -> int:
    h_str, m_str, s_str = match.group(1), match.group(2), match.group(3)
    h = int(h_str) if h_str else 0
    m = int(m_str)
    s = int(s_str)
    return h * 3600 + m * 60 + s


def _base_ydl_opts() -> Dict[str, Any]:
    opts: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "source_address": "0.0.0.0",
        "socket_timeout": 30,
        "retries": 8,
        "fragment_retries": 8,
    }
    node_bin = shutil.which("node")
    if node_bin:
        opts["js_runtimes"] = {"node": {"path": node_bin}}
    return opts


def _score_comment_sentiment(text: str) -> float:
    words = re.findall(r"[a-zA-Z']+", text.lower())
    if not words:
        return 0.0
    pos = sum(1 for w in words if w in POSITIVE_COMMENT_WORDS)
    neg = sum(1 for w in words if w in NEGATIVE_COMMENT_WORDS)
    if pos == 0 and neg == 0:
        return 0.2
    return max(-1.0, min(1.0, (pos - neg) / max(1, pos + neg)))


def check_youtube_source_and_intel(
    url: str,
    confirm_reuse_permission: bool = False,
) -> Dict[str, Any]:
    """Verify accessibility, reuse rights, and collect real metadata + comments without fabricating data."""
    yt_id = extract_youtube_id(url)
    if not yt_id:
        raise ValueError("Invalid YouTube URL. Could not extract an 11-character video ID.")

    meta: Dict[str, Any] = {
        "youtube_id": yt_id,
        "title": "",
        "channel_title": "",
        "description": "",
        "duration_seconds": 0,
        "view_count": None,
        "like_count": None,
        "comment_count": None,
        "license_status": "standard_youtube_license",
        "reuse_permitted": False,
        "rights_reason": "",
        "retention_available": False,
        "retention_note": (
            "Audience retention and private channel analytics require authenticated YouTube Channel Owner "
            "OAuth (yt-analytics.readonly). Proceeding with accessible public metadata, comment timestamps, "
            "and local video/audio intelligence."
        ),
        "comments": [],
        "extracted_timestamps": [],
        "heatmap": [],
    }

    api_used = False
    if settings.youtube_api_key:
        try:
            with httpx.Client(timeout=20) as client:
                v_resp = client.get(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={
                        "part": "snippet,contentDetails,statistics,status",
                        "id": yt_id,
                        "key": settings.youtube_api_key,
                    },
                )
                if v_resp.status_code == 200:
                    items = v_resp.json().get("items", [])
                    if items:
                        item = items[0]
                        snip = item.get("snippet", {})
                        stats = item.get("statistics", {})
                        status = item.get("status", {})
                        meta["title"] = snip.get("title", "")
                        meta["channel_title"] = snip.get("channelTitle", "")
                        meta["description"] = snip.get("description", "")
                        meta["view_count"] = int(stats["viewCount"]) if "viewCount" in stats else None
                        meta["like_count"] = int(stats["likeCount"]) if "likeCount" in stats else None
                        meta["comment_count"] = int(stats["commentCount"]) if "commentCount" in stats else None
                        lic = status.get("license", "youtube")
                        meta["license_status"] = "creativeCommon" if lic == "creativeCommon" else "standard_youtube_license"
                        api_used = True

                # Fetch comments via official YouTube Data API v3
                c_resp = client.get(
                    "https://www.googleapis.com/youtube/v3/commentThreads",
                    params={
                        "part": "snippet",
                        "videoId": yt_id,
                        "maxResults": 100,
                        "order": "relevance",
                        "textFormat": "plainText",
                        "key": settings.youtube_api_key,
                    },
                )
                if c_resp.status_code == 200:
                    for thread in c_resp.json().get("items", []):
                        top = thread.get("snippet", {}).get("topLevelComment", {}).get("snippet", {})
                        meta["comments"].append(
                            {
                                "author": top.get("authorDisplayName", ""),
                                "text": top.get("textDisplay", ""),
                                "likes": int(top.get("likeCount") or 0),
                            }
                        )
        except Exception:
            log_activity("warning", "youtube_intel", "YouTube Data API lookup failed")

    # Supplement with yt-dlp metadata/comments if API key wasn't available or incomplete
    if settings.allow_youtube_downloads and (not api_used or not meta["title"]):
        try:
            import yt_dlp

            ydl_opts = {
                **_base_ydl_opts(),
                "skip_download": True,
                "getcomments": len(meta["comments"]) == 0,
                "extractor_args": {"youtube": {"max_comments": ["120", "all", "0"]}},
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if info:
                    meta["title"] = meta["title"] or info.get("title", "")
                    meta["channel_title"] = meta["channel_title"] or info.get("uploader", "") or info.get("channel", "")
                    meta["description"] = meta["description"] or info.get("description", "")
                    meta["duration_seconds"] = float(info.get("duration") or 0)
                    if meta["view_count"] is None and info.get("view_count") is not None:
                        meta["view_count"] = int(info["view_count"])
                    if meta["like_count"] is None and info.get("like_count") is not None:
                        meta["like_count"] = int(info["like_count"])
                    if meta["comment_count"] is None and info.get("comment_count") is not None:
                        meta["comment_count"] = int(info["comment_count"])
                    lic = str(info.get("license") or "").lower()
                    if "creative commons" in lic or "cc" in lic:
                        meta["license_status"] = "creativeCommon"
                    if not meta["comments"] and info.get("comments"):
                        for c in info["comments"][:120]:
                            meta["comments"].append(
                                {
                                    "author": c.get("author", ""),
                                    "text": c.get("text", ""),
                                    "likes": int(c.get("like_count") or 0),
                                }
                            )
        except Exception as exc:
            if not meta["title"]:
                meta["rights_reason"] = f"Unable to verify YouTube video accessibility: {exc}"

    # Determine reuse rights strictly (never pretend URL alone grants permission)
    if meta["license_status"] == "creativeCommon":
        meta["reuse_permitted"] = True
        meta["rights_reason"] = "Creative Commons Attribution license detected via YouTube metadata."
    elif confirm_reuse_permission:
        meta["reuse_permitted"] = True
        meta["rights_reason"] = (
            "User explicitly confirmed ownership or written reuse permission for this Standard License video."
        )
    else:
        meta["reuse_permitted"] = False
        meta["rights_reason"] = (
            "Standard YouTube License detected. Automatic download/reuse is blocked unless the video is Creative "
            "Commons or you confirm ownership/written permission."
        )

    # Extract timestamps from comments + build heatmap
    extracted_ts: List[Dict[str, Any]] = []
    duration = max(float(meta.get("duration_seconds") or 0), 60.0)
    bucket_sec = 30 if duration > 900 else 15
    buckets: Dict[int, Dict[str, Any]] = {}

    for c in meta["comments"]:
        text = c.get("text", "")
        likes = int(c.get("likes") or 0)
        sentiment = _score_comment_sentiment(text)
        for m in TIMESTAMP_RE.finditer(text):
            sec = parse_timestamp_seconds(m)
            if meta["duration_seconds"] and sec > meta["duration_seconds"]:
                continue
            extracted_ts.append(
                {
                    "seconds": sec,
                    "timestamp": m.group(0),
                    "comment_text": text[:240],
                    "likes": likes,
                    "sentiment": round(sentiment, 2),
                }
            )
            b_idx = sec // bucket_sec
            b_start = b_idx * bucket_sec
            if b_start not in buckets:
                buckets[b_start] = {
                    "bucket_start": b_start,
                    "bucket_end": b_start + bucket_sec,
                    "mentions": 0,
                    "weighted_score": 0.0,
                    "sample_comments": [],
                }
            buckets[b_start]["mentions"] += 1
            buckets[b_start]["weighted_score"] += (1.0 + min(likes, 500) / 50.0) * (1.0 + max(0.0, sentiment))
            if len(buckets[b_start]["sample_comments"]) < 3:
                buckets[b_start]["sample_comments"].append(text[:140])

    meta["extracted_timestamps"] = sorted(extracted_ts, key=lambda x: x["seconds"])
    meta["heatmap"] = sorted(buckets.values(), key=lambda x: x["bucket_start"])
    return meta


def download_authorized_youtube_video(
    url: str,
    dest_dir: Path,
    video_id: str,
    progress_cb: Optional[Callable[[float, str], None]] = None,
) -> Path:
    """Download an authorized YouTube video using yt-dlp into storage/originals."""
    if not settings.allow_youtube_downloads:
        raise ValueError("YouTube downloads are disabled")
    import yt_dlp

    dest_dir.mkdir(parents=True, exist_ok=True)
    out_tmpl = str(dest_dir / f"{video_id}.%(ext)s")

    def hook(d: Dict[str, Any]) -> None:
        if progress_cb and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > 0:
                pct = min(95.0, (downloaded / total) * 100.0)
                progress_cb(pct, f"Downloading authorized YouTube video ({pct:.1f}%)")

    from backend.utils.ffmpeg_helper import get_ffmpeg_bins

    ffmpeg_bin, _ = get_ffmpeg_bins()
    ydl_opts = {
        **_base_ydl_opts(),
        "format": "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4][height<=720]/bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "outtmpl": out_tmpl,
        "merge_output_format": "mp4",
        "ffmpeg_location": ffmpeg_bin,
        "concurrent_fragment_downloads": 4,
        "progress_hooks": [hook],
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = ydl.prepare_filename(info)
        p = Path(filename)
        if not p.exists():
            mp4 = p.with_suffix(".mp4")
            if mp4.exists():
                return mp4
        return p


def save_youtube_intel(video_id: str, meta: Dict[str, Any]) -> None:
    intel_id = f"yt_{uuid.uuid4().hex[:12]}"
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO youtube_intel (
                id, video_id, youtube_id, title, channel_title, description,
                view_count, like_count, comment_count, license_status, reuse_permitted,
                retention_available, retention_note, heatmap_json, comments_json,
                extracted_timestamps_json, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                title=excluded.title,
                channel_title=excluded.channel_title,
                description=excluded.description,
                view_count=excluded.view_count,
                like_count=excluded.like_count,
                comment_count=excluded.comment_count,
                license_status=excluded.license_status,
                reuse_permitted=excluded.reuse_permitted,
                retention_available=excluded.retention_available,
                retention_note=excluded.retention_note,
                heatmap_json=excluded.heatmap_json,
                comments_json=excluded.comments_json,
                extracted_timestamps_json=excluded.extracted_timestamps_json,
                fetched_at=excluded.fetched_at
            """,
            (
                intel_id,
                video_id,
                meta["youtube_id"],
                meta.get("title", ""),
                meta.get("channel_title", ""),
                meta.get("description", ""),
                meta.get("view_count"),
                meta.get("like_count"),
                meta.get("comment_count"),
                meta.get("license_status", "unknown"),
                1 if meta.get("reuse_permitted") else 0,
                1 if meta.get("retention_available") else 0,
                meta.get("retention_note", ""),
                json.dumps(meta.get("heatmap", [])),
                json.dumps(meta.get("comments", [])[:120]),
                json.dumps(meta.get("extracted_timestamps", [])),
                utc_now_iso(),
            ),
        )
