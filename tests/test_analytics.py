import httpx
from fastapi.testclient import TestClient

from backend.database import db_session, encrypt_token, init_db, utc_now_iso
from backend.main import app
from backend.services import analytics_engine as analytics


def test_cumulative_metrics_and_corrections(monkeypatch):
    monkeypatch.setattr(analytics, "utc_now_iso", lambda: "2026-12-28T00:00:00+00:00")
    with TestClient(app) as client:
        url = "/api/analytics"
        data = {"platform": "youtube", "content_id": "same", "likes": 0, "retention_pct": 55}
        for views in [100, 125]:
            assert client.post(url + "/record", json=dict(data, views=views)).status_code == 200
        summary = client.get(url).json()
        assert summary["total_records"] == 2 and summary["total_posts"] == 1
        assert summary["totals"]["views"] == 125
        assert summary["totals"]["likes"] == 0
        assert summary["totals"]["shares"] is None
        assert summary["metrics"][0]["views_change"] == 25
        assert summary["platform_breakdown"][0]["posts"] == 1
        assert all(group["sample_count"] == 1 for group in summary["learning_insights"])
        client.post(url + "/record", json=dict(data, views=115))
        assert client.get(url).json()["metrics"][0]["views_change"] == -10
        client.post(url + "/record", json=dict(data, views=50, platform="instagram"))
        assert client.get(url).json()["totals"]["views"] == 165
        client.post(url + "/record", json=dict(data, views=30, content_id="other"))
        assert client.get(url).json()["total_posts"] == 3
        for patch in ({"views": -1}, {"content_id": ""}, {"publish_id": "missing"}):
            assert client.post(url + "/record", json={**data, "views": 1, **patch}).status_code == 422


def seed_channel():
    init_db()
    with db_session() as conn:
        conn.execute("""UPDATE social_accounts SET account_id='channel', status='connected',
                        encrypted_access_token=? WHERE platform='youtube'""", (encrypt_token("offline-fixture"),))
        conn.executemany("""INSERT INTO publish_queue
            (id,platform,account_id,content_hash,title,media_path,status,platform_post_id,created_at)
            VALUES (?,'youtube','acct_youtube','x','fixture','fixture','published',?,?)""",
                         [(f"p{i}", str(i), utc_now_iso()) for i in range(60)])


def test_sync_full_batches_replay_and_missing_counters(monkeypatch):
    seed_channel()
    sizes = []

    def get(self, url, params, headers):
        ids = params["id"].split(",")
        sizes.append(len(ids))
        assert headers["Authorization"] == "Bearer offline-fixture"
        return httpx.Response(200, json={"items": [
            {"id": remote, "snippet": {"channelId": "channel"}, "statistics": {"viewCount": "10"}}
            for remote in ids
        ]})

    monkeypatch.setattr(httpx.Client, "get", get)
    assert analytics.sync_youtube_published_metrics()["synced"] == 60
    assert analytics.sync_youtube_published_metrics()["unchanged"] == 60
    assert sizes == [50, 10, 50, 10]
    summary = analytics.get_analytics_summary()
    assert summary["total_records"] == summary["total_posts"] == 60
    assert summary["totals"]["views"] == 600
    assert summary["totals"]["likes"] is None and summary["totals"]["saves"] is None
    assert summary["learning_insights"] == []


def test_sync_rejects_foreign_channel_and_recovers_from_partial_response(monkeypatch):
    seed_channel()

    def get(self, url, params, headers):
        ids = params["id"].split(",")
        if len(ids) == 10:
            return httpx.Response(429)
        return httpx.Response(200, json={"items": [
            {"id": ids[0], "snippet": {"channelId": "other"}, "statistics": {"viewCount": "100"}},
            {"id": ids[1], "snippet": {"channelId": "channel"}, "statistics": {"viewCount": "0"}},
            {"id": ids[2], "snippet": {"channelId": "channel"}, "statistics": {}},
        ]})

    monkeypatch.setattr(httpx.Client, "get", get)
    result = analytics.sync_youtube_published_metrics()
    assert result["synced"] == 1 and "429" in result["note"] and "mismatched" in result["note"]
    assert analytics.get_analytics_summary()["totals"]["views"] == 0
