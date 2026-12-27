"""Performance Analytics & Statistical Learning Feedback Engine (strictly real metrics)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any, Dict, List

import httpx
from cryptography.fernet import InvalidToken

from backend.database import db_session, decrypt_token, utc_now_iso
from backend.models import RecordAnalyticsRequest


def record_analytics_metric(req: RecordAnalyticsRequest, data_source: str = "manual") -> Dict[str, Any]:
    views = req.views
    interactions = (req.likes, req.comments, req.shares, req.saves)
    eng_rate = None
    if views and None not in interactions and data_source == "manual":
        eng_rate = round(sum(interactions) * 100 / views, 2)

    m_id = f"met_{uuid.uuid4().hex[:12]}"
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if req.publish_id is None:
            matches = conn.execute(
                """SELECT id FROM publish_queue WHERE platform=? AND status='published'
                   AND (platform_post_id=? OR clip_id=? OR longform_id=?) LIMIT 2""",
                (req.platform, req.content_id, req.content_id, req.content_id),
            ).fetchall()
            if len(matches) > 1:
                raise ValueError("Ambiguous post. Specify the publication ID.")
            if matches:
                req = req.model_copy(update={"publish_id": matches[0]["id"]})
        if req.publish_id is not None:
            post = conn.execute(
                "SELECT * FROM publish_queue WHERE id=? AND platform=?", (req.publish_id, req.platform)
            ).fetchone()
            if not post or req.content_id not in (post["clip_id"], post["longform_id"], post["id"], post["platform_post_id"]):
                raise ValueError("Publication and content do not match")
            if data_source == "api":
                last = conn.execute(
                    """SELECT id, views, likes, comments, data_source FROM analytics_metrics
                       WHERE publish_id=? ORDER BY recorded_at DESC, rowid DESC LIMIT 1""",
                    (req.publish_id,),
                ).fetchone()
                if last and tuple(last)[1:] == (views, req.likes, req.comments, 'api'):
                    return {"id": last["id"], "engagement_rate": None, "unchanged": True}
        conn.execute(
            """
            INSERT INTO analytics_metrics (
                id, publish_id, platform, content_id, content_type, views, likes, comments,
                shares, saves, avg_view_duration_sec, retention_pct, subscriber_delta,
                engagement_rate, editing_style, subtitle_preset, hook_type, duration_sec,
                topic_category, opening_style, editing_density, narrative_structure,
                data_source, recorded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                m_id,
                req.publish_id,
                req.platform,
                req.content_id,
                req.content_type,
                views,
                req.likes,
                req.comments,
                req.shares,
                req.saves,
                req.avg_view_duration_sec,
                req.retention_pct,
                req.subscriber_delta,
                eng_rate,
                req.editing_style,
                req.subtitle_preset,
                req.hook_type,
                req.duration_sec,
                req.topic_category,
                req.opening_style,
                req.editing_density,
                req.narrative_structure,
                data_source,
                utc_now_iso(),
            ),
        )
    return {"id": m_id, "engagement_rate": eng_rate}


def sync_youtube_published_metrics() -> Dict[str, Any]:
    """Fetch genuine statistics from YouTube Data API v3 for published YouTube videos when connected."""
    with db_session() as conn:
        accounts = conn.execute(
            "SELECT * FROM social_accounts WHERE platform='youtube' AND status='connected' AND account_id<>''"
        ).fetchall()
        published = conn.execute(
            """SELECT * FROM publish_queue WHERE platform='youtube' AND status='published'
               AND platform_post_id<>'' ORDER BY id"""
        ).fetchall()
    by_account = defaultdict(dict)
    for post in published:
        by_account[post["account_id"]][post["platform_post_id"]] = post
    synced = unchanged = 0
    issues = []
    for account in accounts:
        posts = by_account.pop(account["id"], {})
        if not posts:
            continue
        try:
            token = decrypt_token(account["encrypted_access_token"])
        except (InvalidToken, ValueError, TypeError):
            token = None
        if not token:
            issues.append("Reconnect the channel")
            continue
        ids = list(posts)
        with httpx.Client(timeout=20) as client:
            for start in range(0, len(ids), 50):
                batch = ids[start:start + 50]
                try:
                    response = client.get(
                        "https://www.googleapis.com/youtube/v3/videos",
                        params={"part": "snippet,statistics", "id": ",".join(batch)},
                        headers={"Authorization": f"Bearer {token}"},
                    )
                    if response.status_code != 200:
                        issues.append(f"YouTube HTTP {response.status_code}")
                        break
                    results = {item["id"]: item for item in response.json()["items"]}
                except (httpx.HTTPError, KeyError, TypeError, ValueError):
                    issues.append("YouTube response unavailable")
                    break
                for remote_id in batch:
                    post = posts[remote_id]
                    item = results.get(remote_id, {})
                    if not isinstance(item.get("snippet"), dict) or item["snippet"].get("channelId") != account["account_id"]:
                        issues.append("Missing or mismatched channel")
                        continue
                    stats = item.get("statistics")
                    if not isinstance(stats, dict):
                        issues.append("Invalid or incomplete counters")
                        continue
                    try:
                        req = RecordAnalyticsRequest(
                            publish_id=post["id"], platform="youtube",
                            content_id=post["clip_id"] or post["longform_id"] or post["id"],
                            content_type="longform" if post["longform_id"] else "short",
                            views=stats["viewCount"], likes=stats.get("likeCount"),
                            comments=stats.get("commentCount"),
                        )
                        result = record_analytics_metric(req, data_source="api")
                    except (ValueError, KeyError, TypeError):
                        issues.append("Invalid or incomplete counters")
                        continue
                    if result.get("unchanged"):
                        unchanged += 1
                    else:
                        synced += 1
    if by_account:
        issues.append("Unassigned or disconnected channel")
    note = f"{synced} new snapshots, {unchanged} unchanged."
    if issues:
        note += " " + ". ".join(sorted(set(issues)))
    return {"synced": synced, "unchanged": unchanged, "note": note}


def _latest(conn):
    """Keep separate publication identities and compare adjacent cumulative samples."""
    rows = conn.execute("""
        SELECT m.*, p.account_id, p.platform_post_id
        FROM analytics_metrics m LEFT JOIN publish_queue p
        ON p.id=m.publish_id AND p.platform=m.platform
        ORDER BY m.recorded_at DESC, m.rowid DESC
    """)
    latest = {}
    compared = set()
    count = 0
    for row in rows:
        count += 1
        key = (row["platform"], row["account_id"], row["platform_post_id"] or row["publish_id"] or row["content_id"])
        if key not in latest:
            metric = dict(row)
            if metric["data_source"] == "api":
                metric.update(shares=None, saves=None, engagement_rate=None)
            metric["views_change"] = None
            latest[key] = metric
        elif key not in compared:
            current = latest[key]
            if current["data_source"] == row["data_source"] and None not in (current["views"], row["views"]):
                current["views_change"] = current["views"] - row["views"]
            compared.add(key)
    return list(latest.values()), count


def _manual_insights(metrics):
    """Descriptive manual results only. No provider-derived ranking or automatic edits."""
    dimensions = [
        ("hook", lambda m: m.get("hook_type") or ""),
        ("subtitle_preset", lambda m: m.get("subtitle_preset") or ""),
        ("editing_style", lambda m: m.get("editing_style") or ""),
        ("topic", lambda m: m.get("topic_category") or ""),
        ("opening_style", lambda m: m.get("opening_style") or ""),
        ("editing_density", lambda m: m.get("editing_density") or ""),
        ("narrative_structure", lambda m: m.get("narrative_structure") or ""),
        (
            "duration",
            lambda m: (
                "short_20_35"
                if (m.get("duration_sec") or 0) <= 35
                else ("mid_35_75" if (m.get("duration_sec") or 0) <= 75 else "ext_75_120")
            )
            if (m.get("duration_sec") or 0) > 0
            else "",
        ),
    ]

    insights = []
    for category, extract in dimensions:
        groups = defaultdict(list)
        for metric in metrics:
            key = extract(metric)
            if key and metric["data_source"] == "manual" and metric["views"] and metric["likes"] is not None:
                groups[(metric["platform"], metric["account_id"], key)].append(metric)
        for (platform, account, key), group in groups.items():
            likes = sum(m["likes"] for m in group)
            views = sum(m["views"] for m in group)
            rate = round(100 * likes / views, 2)
            insights.append({
                "category": category, "key": key, "sample_count": len(group), "platform": platform,
                "account_id": account, "likes_per_100_views": rate,
                "summary": f"{platform}: {likes} likes across {views} views from {len(group)} manually recorded posts.",
            })
    return sorted(insights, key=lambda item: item["likes_per_100_views"], reverse=True)


def _counters(group):
    totals = {}
    for name in ("views", "likes", "comments", "shares", "saves"):
        values = [m[name] for m in group]
        totals[name] = sum(values) if values and None not in values else None
    return totals


def get_analytics_summary() -> Dict[str, Any]:
    with db_session() as conn:
        metrics, count = _latest(conn)
        total_shorts = conn.execute("SELECT COUNT(*) FROM clips WHERE status != 'rejected'").fetchone()[0]
        total_exported = conn.execute("SELECT COUNT(*) FROM clips WHERE export_path IS NOT NULL").fetchone()[0]
        total_exported += conn.execute("SELECT COUNT(*) FROM longform_projects WHERE export_path IS NOT NULL").fetchone()[0]
        total_published = conn.execute("SELECT COUNT(*) FROM publish_queue WHERE status = 'published'").fetchone()[0]

    groups = defaultdict(list)
    for metric in metrics:
        groups[metric["platform"]].append(metric)
    breakdown = []
    for platform, group in groups.items():
        counters = _counters(group)
        engagement = None
        if counters["views"] and None not in counters.values() and all(m["engagement_rate"] is not None for m in group):
            engagement = round(100 * sum(counters[k] for k in ("likes", "comments", "shares", "saves")) / counters["views"], 2)
        breakdown.append({
            **counters, "platform": platform, "posts": len(group), "avg_engagement": engagement,
            "avg_view_duration_sec": group[0]["avg_view_duration_sec"] if len(group) == 1 else None,
            "retention_pct": group[0]["retention_pct"] if len(group) == 1 else None,
        })
    insights = _manual_insights(metrics)

    def _top_by(category):
        return [item for item in insights if item["category"] == category][:5]

    return {
        "total_records": count, "total_posts": len(metrics),
        "totals": {
            "generated_shorts": total_shorts, "exported_videos": total_exported,
            "published_videos": total_published, **_counters(metrics),
        },
        "metrics": metrics,
        "platform_breakdown": breakdown,
        "learning_mode": "shadow",
        "learning_note": "Latest counts per post. Changes compare adjacent snapshots. Manual comparisons do not affect edits.",
        "learning_insights": insights,
        "best_topics": _top_by("topic"),
        "best_hooks": _top_by("hook"),
        "best_durations": _top_by("duration"),
        "best_opening_styles": _top_by("opening_style"),
        "best_subtitle_presets": _top_by("subtitle_preset"),
    }
