"""Performance Analytics & Statistical Learning Feedback Engine (strictly real metrics)."""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

import httpx

from backend.database import db_session, decrypt_token, log_activity, utc_now_iso
from backend.models import RecordAnalyticsRequest


def record_analytics_metric(req: RecordAnalyticsRequest, data_source: str = "manual") -> Dict[str, Any]:
    views = max(0, req.views)
    eng_rate = 0.0
    if views > 0:
        eng_rate = round(((req.likes + req.comments + req.shares + req.saves) / views) * 100.0, 2)

    m_id = f"met_{uuid.uuid4().hex[:12]}"
    with db_session() as conn:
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
    recompute_learning_insights()
    return {"id": m_id, "engagement_rate": eng_rate}


def sync_youtube_published_metrics() -> Dict[str, Any]:
    """Fetch genuine statistics from YouTube Data API v3 for published YouTube videos when connected."""
    synced = 0
    note = ""
    with db_session() as conn:
        acct = conn.execute("SELECT * FROM social_accounts WHERE platform = 'youtube'").fetchone()
        pubs = conn.execute(
            "SELECT * FROM publish_queue WHERE platform = 'youtube' AND status = 'published' AND platform_post_id IS NOT NULL"
        ).fetchall()

    if not pubs:
        return {"synced": 0, "note": "No published YouTube videos yet."}

    token = decrypt_token(acct["encrypted_access_token"]) if acct and acct["status"] == "connected" else None
    if not token:
        return {"synced": 0, "note": "YouTube OAuth not connected; cannot fetch channel analytics."}

    ids = [p["platform_post_id"] for p in pubs if p["platform_post_id"]]
    try:
        with httpx.Client(timeout=20) as client:
            resp = client.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "statistics", "id": ",".join(ids[:25])},
                headers={"Authorization": f"Bearer {token}"},
            )
            if resp.status_code == 200:
                by_vid = {it["id"]: it.get("statistics", {}) for it in resp.json().get("items", [])}
                for p in pubs:
                    st = by_vid.get(p["platform_post_id"])
                    if not st:
                        continue
                    req = RecordAnalyticsRequest(
                        publish_id=p["id"],
                        platform="youtube",
                        content_id=p["clip_id"] or p["longform_id"] or p["id"],
                        content_type="longform" if p["longform_id"] else "short",
                        views=int(st.get("viewCount") or 0),
                        likes=int(st.get("likeCount") or 0),
                        comments=int(st.get("commentCount") or 0),
                        shares=0,
                        saves=0,
                    )
                    record_analytics_metric(req, data_source="api")
                    synced += 1
            else:
                note = f"YouTube API returned HTTP {resp.status_code}"
    except Exception as exc:
        note = str(exc)

    return {"synced": synced, "note": note or f"Synced {synced} YouTube video stats (retention requires yt-analytics.readonly)"}


def recompute_learning_insights() -> List[Dict[str, Any]]:
    """Compute transparent statistical ranking adjustments from actual recorded results."""
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM analytics_metrics").fetchall()
        metrics = [dict(r) for r in rows]

    if not metrics:
        return []

    global_avg_eng = sum(float(m["engagement_rate"] or 0) for m in metrics) / len(metrics)
    global_avg_eng = max(0.5, global_avg_eng)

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

    insights: List[Dict[str, Any]] = []
    with db_session() as conn:
        for cat, extractor in dimensions:
            groups: Dict[str, List[float]] = {}
            for m in metrics:
                k = extractor(m)
                if not k:
                    continue
                groups.setdefault(k, []).append(float(m.get("engagement_rate") or 0.0))

            for k, vals in groups.items():
                avg_e = sum(vals) / len(vals)
                ratio = avg_e / global_avg_eng
                # Conservative statistical multiplier damped by sample count
                damping = min(1.0, len(vals) / 5.0)
                raw_mult = 0.85 + ratio * 0.15
                mult = round(max(0.82, min(1.25, 1.0 + (raw_mult - 1.0) * damping)), 3)
                summary = (
                    f"{k.replace('_', ' ')} averages {avg_e:.2f}% engagement across {len(vals)} recorded video(s) "
                    f"({mult:.2f}x statistical ranking weight)."
                )
                conn.execute(
                    """
                    INSERT INTO learning_insights (id, category, key, score_multiplier, sample_count, avg_engagement, summary, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(category, key) DO UPDATE SET
                        score_multiplier=excluded.score_multiplier,
                        sample_count=excluded.sample_count,
                        avg_engagement=excluded.avg_engagement,
                        summary=excluded.summary,
                        updated_at=excluded.updated_at
                    """,
                    (
                        f"ins_{uuid.uuid4().hex[:10]}",
                        cat,
                        k,
                        mult,
                        len(vals),
                        round(avg_e, 2),
                        summary,
                        utc_now_iso(),
                    ),
                )
                insights.append(
                    {
                        "category": cat,
                        "key": k,
                        "score_multiplier": mult,
                        "sample_count": len(vals),
                        "avg_engagement": round(avg_e, 2),
                        "summary": summary,
                    }
                )
    log_activity("info", "analytics", f"Updated {len(insights)} statistical ranking insights from {len(metrics)} record(s)")
    return insights


def get_analytics_summary() -> Dict[str, Any]:
    with db_session() as conn:
        metrics = [dict(r) for r in conn.execute("SELECT * FROM analytics_metrics ORDER BY recorded_at DESC").fetchall()]
        insights = [dict(r) for r in conn.execute("SELECT * FROM learning_insights ORDER BY avg_engagement DESC").fetchall()]
        total_shorts = conn.execute("SELECT COUNT(*) FROM clips WHERE status != 'rejected'").fetchone()[0]
        total_exported = conn.execute("SELECT COUNT(*) FROM clips WHERE export_path IS NOT NULL").fetchone()[0] + conn.execute("SELECT COUNT(*) FROM longform_projects WHERE export_path IS NOT NULL").fetchone()[0]
        total_published = conn.execute("SELECT COUNT(*) FROM publish_queue WHERE status = 'published'").fetchone()[0]

    by_platform: Dict[str, Dict[str, Any]] = {}
    for m in metrics:
        p = m["platform"]
        slot = by_platform.setdefault(
            p,
            {
                "platform": p,
                "posts": 0,
                "views": 0,
                "likes": 0,
                "comments": 0,
                "shares": 0,
                "saves": 0,
                "avg_view_duration_sec": None,
                "retention_pct": None,
                "avg_engagement": 0.0,
                "_avd_vals": [],
                "_ret_vals": [],
            },
        )
        slot["posts"] += 1
        slot["views"] += int(m["views"] or 0)
        slot["likes"] += int(m["likes"] or 0)
        slot["comments"] += int(m["comments"] or 0)
        slot["shares"] += int(m["shares"] or 0)
        slot["saves"] += int(m.get("saves") or 0)
        if m.get("avg_view_duration_sec") is not None:
            slot["_avd_vals"].append(float(m["avg_view_duration_sec"]))
        if m.get("retention_pct") is not None:
            slot["_ret_vals"].append(float(m["retention_pct"]))

    for slot in by_platform.values():
        if slot["views"] > 0:
            slot["avg_engagement"] = round(
                ((slot["likes"] + slot["comments"] + slot["shares"] + slot["saves"]) / slot["views"]) * 100.0, 2
            )
        if slot["_avd_vals"]:
            slot["avg_view_duration_sec"] = round(sum(slot["_avd_vals"]) / len(slot["_avd_vals"]), 1)
        if slot["_ret_vals"]:
            slot["retention_pct"] = round(sum(slot["_ret_vals"]) / len(slot["_ret_vals"]), 1)
        slot.pop("_avd_vals", None)
        slot.pop("_ret_vals", None)

    def _top_by(cat: str) -> List[Dict[str, Any]]:
        return [ins for ins in insights if ins["category"] == cat][:5]

    learning_mode = (
        "statistical_rule_ranking"
        if len(metrics) < 30
        else "predictive_ready_statistical"
    )
    learning_note = (
        f"Using transparent statistical ranking across {len(metrics)} recorded post(s). "
        "Predictive ML modeling is deferred until >= 30 reliable labeled posts exist."
    )

    return {
        "total_records": len(metrics),
        "totals": {
            "generated_shorts": total_shorts,
            "exported_videos": total_exported,
            "published_videos": total_published,
            "views": sum(int(m["views"] or 0) for m in metrics),
            "likes": sum(int(m["likes"] or 0) for m in metrics),
            "comments": sum(int(m["comments"] or 0) for m in metrics),
            "shares": sum(int(m["shares"] or 0) for m in metrics),
            "saves": sum(int(m.get("saves") or 0) for m in metrics),
        },
        "metrics": metrics,
        "platform_breakdown": list(by_platform.values()),
        "learning_mode": learning_mode,
        "learning_note": learning_note,
        "learning_insights": insights,
        "best_topics": _top_by("topic"),
        "best_hooks": _top_by("hook"),
        "best_durations": _top_by("duration"),
        "best_opening_styles": _top_by("opening_style"),
        "best_subtitle_presets": _top_by("subtitle_preset"),
    }
