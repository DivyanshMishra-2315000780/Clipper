"""Official Social Media OAuth 2.0 Integration & Platform Publishing Adapters."""

from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import httpx

from backend.config import settings
from backend.database import db_session, decrypt_token, encrypt_token, log_activity, utc_now_iso
from backend.services.publishing_manager import can_execute_publish, get_publishing_auth_status

# Ephemeral OAuth CSRF state store (in-memory for local OAuth callbacks)
_OAUTH_STATES: Dict[str, Dict[str, str]] = {}


def compute_content_hash(media_path: str, title: str) -> str:
    p = Path(media_path)
    h = hashlib.sha256()
    h.update(title.strip().lower().encode("utf-8"))
    if p.exists():
        h.update(str(p.stat().st_size).encode("utf-8"))
        with open(p, "rb") as f:
            h.update(f.read(256 * 1024))
    return h.hexdigest()[:32]


def get_oauth_config_status() -> Dict[str, Dict[str, Any]]:
    return {
        "youtube": {
            "configured": bool(settings.youtube_client_id and settings.youtube_client_secret),
            "redirect_uri": settings.youtube_redirect_uri,
            "scopes": "youtube.upload youtube.readonly yt-analytics.readonly",
            "docs_note": "Create a Google Cloud OAuth 2.0 Web Client with YouTube Data API v3 enabled.",
        },
        "instagram": {
            "configured": bool(settings.instagram_client_id and settings.instagram_client_secret),
            "redirect_uri": settings.instagram_redirect_uri,
            "scopes": "instagram_basic instagram_content_publish pages_show_list",
            "docs_note": "Requires Meta App with Instagram Graph API & Business/Creator account.",
        },
        "tiktok": {
            "configured": bool(settings.tiktok_client_key and settings.tiktok_client_secret),
            "redirect_uri": settings.tiktok_redirect_uri,
            "scopes": "user.info.basic video.publish",
            "docs_note": "Requires TikTok for Developers app with Content Posting API approved.",
        },
        "snapchat": {
            "configured": bool(settings.snapchat_client_id and settings.snapchat_client_secret),
            "redirect_uri": settings.snapchat_redirect_uri,
            "scopes": "snapchat-marketing-api (export-ready Spotlight workflow built-in)",
            "docs_note": "Export-ready Spotlight bundle works automatically; direct Spotlight API requires Snap Partner approval.",
        },
    }


def build_oauth_authorize_url(platform: str) -> str:
    state = secrets.token_urlsafe(24)
    _OAUTH_STATES[state] = {"platform": platform, "created_at": utc_now_iso()}

    if platform == "youtube":
        if not settings.youtube_client_id:
            raise ValueError("YOUTUBE_CLIENT_ID is not configured in .env / Settings.")
        params = {
            "client_id": settings.youtube_client_id,
            "redirect_uri": settings.youtube_redirect_uri,
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics.readonly",
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urllib.parse.urlencode(params)}"

    if platform == "instagram":
        if not settings.instagram_client_id:
            raise ValueError("INSTAGRAM_CLIENT_ID is not configured in .env / Settings.")
        params = {
            "client_id": settings.instagram_client_id,
            "redirect_uri": settings.instagram_redirect_uri,
            "scope": "instagram_basic,instagram_content_publish,pages_show_list",
            "response_type": "code",
            "state": state,
        }
        return f"https://www.facebook.com/v20.0/dialog/oauth?{urllib.parse.urlencode(params)}"

    if platform == "tiktok":
        if not settings.tiktok_client_key:
            raise ValueError("TIKTOK_CLIENT_KEY is not configured in .env / Settings.")
        params = {
            "client_key": settings.tiktok_client_key,
            "scope": "user.info.basic,video.publish",
            "response_type": "code",
            "redirect_uri": settings.tiktok_redirect_uri,
            "state": state,
        }
        return f"https://www.tiktok.com/v2/auth/authorize/?{urllib.parse.urlencode(params)}"

    if platform == "snapchat":
        if not settings.snapchat_client_id:
            raise ValueError(
                "SNAPCHAT_CLIENT_ID is not configured. Snapchat Spotlight uses the automatic export-ready workflow."
            )
        params = {
            "client_id": settings.snapchat_client_id,
            "redirect_uri": settings.snapchat_redirect_uri,
            "response_type": "code",
            "scope": "snapchat-marketing-api",
            "state": state,
        }
        return f"https://accounts.snapchat.com/login/oauth2/authorize?{urllib.parse.urlencode(params)}"

    raise ValueError(f"Unsupported platform: {platform}")


def handle_oauth_callback(platform: str, code: str, state: str) -> Dict[str, Any]:
    saved = _OAUTH_STATES.pop(state, None)
    if not saved or saved.get("platform") != platform:
        raise ValueError("Invalid or expired OAuth state token.")

    now = datetime.now(timezone.utc)
    if not timedelta(0) <= now - datetime.fromisoformat(saved["created_at"]) <= timedelta(minutes=10):
        raise ValueError("Authorization expired.")
    access_token = ""
    refresh_token = ""
    expires_in = 3600
    account_name = f"{platform.title()} Account"
    account_id = ""
    scopes = ""

    with httpx.Client(timeout=25) as client:
        if platform == "youtube":
            resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.youtube_client_id,
                    "client_secret": settings.youtube_client_secret,
                    "redirect_uri": settings.youtube_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            resp.raise_for_status()
            tok = resp.json()
            access_token = tok["access_token"]
            refresh_token = tok.get("refresh_token", "")
            expires_in = int(tok.get("expires_in", 3600))
            scopes = tok.get("scope", "youtube.upload")
            # Fetch channel info
            ch = client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if ch.status_code != 200 or len(ch.json().get("items", [])) != 1:
                raise ValueError("A single channel identity is required.")
            if ch.status_code == 200 and ch.json().get("items"):
                c0 = ch.json()["items"][0]
                account_id = c0["id"]
                account_name = c0["snippet"]["title"]

        elif platform == "instagram":
            resp = client.get(
                "https://graph.facebook.com/v20.0/oauth/access_token",
                params={
                    "client_id": settings.instagram_client_id,
                    "client_secret": settings.instagram_client_secret,
                    "redirect_uri": settings.instagram_redirect_uri,
                    "code": code,
                },
            )
            resp.raise_for_status()
            tok = resp.json()
            access_token = tok["access_token"]
            expires_in = int(tok.get("expires_in", 5184000))
            scopes = "instagram_basic,instagram_content_publish"
            me = client.get("https://graph.facebook.com/v20.0/me", params={"access_token": access_token})
            if me.status_code == 200:
                account_id = me.json().get("id", "")
                account_name = me.json().get("name", account_name)

        elif platform == "tiktok":
            resp = client.post(
                "https://open.tiktokapis.com/v2/oauth/token/",
                data={
                    "client_key": settings.tiktok_client_key,
                    "client_secret": settings.tiktok_client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.tiktok_redirect_uri,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            resp.raise_for_status()
            tok = resp.json()
            access_token = tok["access_token"]
            refresh_token = tok.get("refresh_token", "")
            expires_in = int(tok.get("expires_in", 86400))
            account_id = tok.get("open_id", "")
            scopes = tok.get("scope", "video.publish")

        elif platform == "snapchat":
            resp = client.post(
                "https://accounts.snapchat.com/login/oauth2/access_token",
                data={
                    "client_id": settings.snapchat_client_id,
                    "client_secret": settings.snapchat_client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.snapchat_redirect_uri,
                },
            )
            resp.raise_for_status()
            tok = resp.json()
            access_token = tok["access_token"]
            refresh_token = tok.get("refresh_token", "")
            expires_in = int(tok.get("expires_in", 3600))

    expires_at = (now + timedelta(seconds=expires_in)).isoformat()
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if platform == "youtube":
            slot = conn.execute("SELECT account_id FROM social_accounts WHERE platform=?", (platform,)).fetchone()
            if not account_id or not slot or slot[0] and slot[0] != account_id:
                raise ValueError("Use the original channel or add another in the hosted workspace.")
        conn.execute(
            """
            UPDATE social_accounts
            SET account_name = ?, account_id = ?, scopes = ?,
                encrypted_access_token = ?, encrypted_refresh_token = ?,
                token_expires_at = ?, status = 'connected', connected_at = ?, updated_at = ?
            WHERE platform = ?
            """,
            (
                account_name,
                account_id,
                scopes,
                encrypt_token(access_token),
                encrypt_token(refresh_token),
                expires_at,
                now.isoformat(),
                now.isoformat(),
                platform,
            ),
        )
    log_activity("info", "oauth", f"Connected {platform} account")
    return {"platform": platform, "account_name": account_name, "status": "connected"}


def disconnect_social_account(platform: str) -> None:
    for key, value in list(_OAUTH_STATES.items()):
        if value["platform"] == platform:
            _OAUTH_STATES.pop(key, None)
    new_status = "export_only" if platform == "snapchat" else "disconnected"
    with db_session() as conn:
        conn.execute(
            """
            UPDATE social_accounts
            SET encrypted_access_token = NULL, encrypted_refresh_token = NULL,
                token_expires_at = NULL, status = ?, updated_at = ?
            WHERE platform = ?
            """,
            (new_status, utc_now_iso(), platform),
        )
    log_activity("info", "oauth", f"Disconnected {platform} account")


def _refresh_youtube_token_if_needed(acct: Dict[str, Any]) -> str:
    access_token = decrypt_token(acct.get("encrypted_access_token")) or ""
    refresh_token = decrypt_token(acct.get("encrypted_refresh_token")) or ""
    exp_str = acct.get("token_expires_at")
    needs_refresh = False
    if exp_str:
        try:
            exp_dt = datetime.fromisoformat(exp_str)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt <= datetime.now(timezone.utc) + timedelta(minutes=2):
                needs_refresh = True
        except Exception:
            pass

    if needs_refresh and refresh_token and settings.youtube_client_id:
        with httpx.Client(timeout=20) as client:
            resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.youtube_client_id,
                    "client_secret": settings.youtube_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            tok = resp.json()
            access_token = tok["access_token"]
            new_exp = (datetime.now(timezone.utc) + timedelta(seconds=int(tok.get("expires_in", 3600)))).isoformat()
            with db_session() as conn:
                conn.execute(
                    "UPDATE social_accounts SET encrypted_access_token = ?, token_expires_at = ?, updated_at = ? WHERE platform = 'youtube'",
                    (encrypt_token(access_token), new_exp, utc_now_iso()),
                )
    return access_token


def create_snapchat_export_bundle(pub_item: Dict[str, Any]) -> Path:
    """Create a complete export-ready Snapchat Spotlight bundle when direct API is unavailable."""
    dirs = settings.ensure_directories()
    bundle_dir = dirs["exports"] / f"snapchat_{pub_item['id']}"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    media = Path(pub_item["media_path"])
    shutil.copy2(media, bundle_dir / "spotlight_video.mp4")
    thumb = Path(pub_item.get("thumbnail_path") or "")
    if thumb.is_file():
        shutil.copy2(thumb, bundle_dir / "cover_thumbnail.jpg")
    meta = json.loads(pub_item.get("metadata_json") or "{}")
    (bundle_dir / "metadata.json").write_text(
        json.dumps(
            {
                "title": pub_item["title"],
                "caption": pub_item["caption"],
                "metadata": meta,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (bundle_dir / "SNAPCHAT_UPLOAD_GUIDE.txt").write_text(
        f"Snapchat Spotlight Export Bundle\n"
        f"Title: {pub_item['title']}\n"
        f"Caption: {pub_item['caption']}\n\n"
        f"Direct Snapchat Spotlight publishing requires Snap Partner API approval.\n"
        f"Upload 'spotlight_video.mp4' via Snapchat App or Snap Web Creator Portal.\n",
        encoding="utf-8",
    )
    return bundle_dir


def enqueue_publish_item(
    platform: str,
    title: str,
    caption: str,
    media_path: str,
    thumbnail_path: Optional[str] = None,
    clip_id: Optional[str] = None,
    longform_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    scheduled_for: Optional[str] = None,
) -> Dict[str, Any]:
    """Queue a clip or longform video for publishing with duplicate prevention."""
    c_hash = compute_content_hash(media_path, title)
    auth = get_publishing_auth_status()
    initial_status = "approved" if (platform == "snapchat" and not scheduled_for and auth["mode"] == "autonomous" and auth["is_authorized"]) else "pending_approval"

    with db_session() as conn:
        dup = conn.execute(
            """
            SELECT id, status FROM publish_queue
            WHERE content_hash = ? AND platform = ? AND status IN ('published', 'publishing', 'approved', 'pending_approval', 'export_ready')
            """,
            (c_hash, platform),
        ).fetchone()
        if dup:
            raise ValueError(
                f"Duplicate prevented: this content is already in the {platform} queue/history (id={dup['id']}, status={dup['status']})."
            )

        pub_id = f"pub_{uuid.uuid4().hex[:12]}"
        acct = conn.execute("SELECT id FROM social_accounts WHERE platform = ?", (platform,)).fetchone()
        acct_id = acct["id"] if acct else None
        conn.execute(
            """
            INSERT INTO publish_queue (
                id, clip_id, longform_id, platform, account_id, content_hash, title, caption,
                metadata_json, media_path, thumbnail_path, status, scheduled_for, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pub_id,
                clip_id,
                longform_id,
                platform,
                acct_id,
                c_hash,
                title,
                caption,
                json.dumps(metadata or {}),
                media_path,
                thumbnail_path,
                initial_status,
                scheduled_for,
                utc_now_iso(),
            ),
        )
        row = dict(conn.execute("SELECT * FROM publish_queue WHERE id = ?", (pub_id,)).fetchone())

    log_activity("info", "publishing", f"Queued '{title}' for {platform} ({initial_status})")
    return row


def publish_item_job(
    job_id: str,
    pub_id: str,
    payload: Dict[str, Any],
    progress_cb: Callable[[float, str], None],
) -> Dict[str, Any]:
    """Legacy grants and upload flags cannot authorize an external transfer."""
    allowed, reason = can_execute_publish(is_manual_trigger=bool(payload.get("manual_trigger")))
    with db_session() as conn:
        row = conn.execute("SELECT * FROM publish_queue WHERE id = ?", (pub_id,)).fetchone()
        if not row or row["status"] != "approved":
            raise InterruptedError("Item is no longer approved")
        pub = dict(row)
        if pub["platform"] != "snapchat" or pub["scheduled_for"]:
            allowed, reason = False, "Held for rights, destination and schedule review"
        if not allowed:
            conn.execute(
                "UPDATE publish_queue SET status = 'pending_approval', error_message = ? WHERE id = ? AND status = 'approved'",
                (reason, pub_id),
            )
        else:
            claimed = conn.execute(
                "UPDATE publish_queue SET status = 'publishing', attempts = attempts + 1 WHERE id = ? AND status = 'approved'",
                (pub_id,),
            )
            if not claimed.rowcount:
                raise InterruptedError("Approval withdrawn")
    if not allowed:
        raise InterruptedError(reason)

    try:
        progress_cb(20.0, "Preparing local Spotlight export...")
        if not Path(pub["media_path"]).is_file():
            raise FileNotFoundError("Rendered media missing")
        bundle = create_snapchat_export_bundle(pub)
        with db_session() as conn:
            saved = conn.execute(
                """UPDATE publish_queue SET status = 'export_ready', upload_progress = 100,
                   export_bundle_path = ?, error_message = NULL WHERE id = ? AND status = 'publishing'""",
                (str(bundle), pub_id),
            )
            if not saved.rowcount:
                raise InterruptedError("Export authorization withdrawn")
        return {"status": "export_ready", "bundle_path": str(bundle)}
    except Exception:
        with db_session() as conn:
            conn.execute(
                "UPDATE publish_queue SET status = 'failed', error_message = 'Local export interrupted' "
                "WHERE id = ? AND status = 'publishing'", (pub_id,),
            )
        raise


def _legacy_provider_transfer(pub: Dict[str, Any], acct: Dict[str, Any], progress_cb: Callable) -> Dict[str, Any]:
    """Retain adapter code for contract migration. Never register as a worker."""
    platform, pub_id, media_path = pub["platform"], pub["id"], Path(pub["media_path"])
    if acct.get("status") != "connected" or not acct.get("encrypted_access_token"):
        err = f"{platform.title()} account is not connected via OAuth. Connect in Connected Accounts first."
        with db_session() as conn:
            conn.execute(
                "UPDATE publish_queue SET status = 'failed', error_message = ?, upload_progress = 0 WHERE id = ?",
                (err, pub_id),
            )
        raise RuntimeError(err)

    meta = json.loads(pub.get("metadata_json") or "{}")
    post_id = ""
    post_url = ""

    try:
        if platform == "youtube":
            token = _refresh_youtube_token_if_needed(acct)
            progress_cb(45.0, "Initiating YouTube Data API v3 resumable upload...")
            video_meta = {
                "snippet": {
                    "title": pub["title"][:100],
                    "description": pub["caption"] or pub["title"],
                    "tags": meta.get("keywords", [])[:15],
                    "categoryId": "22",
                },
                "status": {"privacyStatus": "private"},  # Safe default unless user changes on YT
            }
            with httpx.Client(timeout=180) as client:
                init_resp = client.post(
                    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json; charset=UTF-8",
                        "X-Upload-Content-Type": "video/mp4",
                        "X-Upload-Content-Length": str(media_path.stat().st_size),
                    },
                    json=video_meta,
                )
                init_resp.raise_for_status()
                upload_url = init_resp.headers["Location"]
                progress_cb(70.0, "Uploading MP4 bytes to YouTube...")
                with open(media_path, "rb") as vf:
                    up_resp = client.put(
                        upload_url,
                        headers={"Content-Type": "video/mp4"},
                        content=vf.read(),
                    )
                    up_resp.raise_for_status()
                    res_json = up_resp.json()
                    post_id = res_json["id"]
                    post_url = f"https://www.youtube.com/watch?v={post_id}"

        elif platform == "instagram":
            token = decrypt_token(acct.get("encrypted_access_token")) or ""
            ig_user_id = acct.get("account_id")
            if not ig_user_id:
                raise RuntimeError("Instagram Business/Creator Account ID missing from OAuth profile.")
            # Instagram Graph API requires a publicly reachable video_url; local file must be hosted or staged
            public_url = meta.get("public_media_url")
            if not public_url:
                raise RuntimeError(
                    "Instagram Graph API requires a public HTTPS video_url for container upload. "
                    "Use Export MP4 or configure a staging HTTPS URL."
                )
            with httpx.Client(timeout=60) as client:
                c_resp = client.post(
                    f"https://graph.facebook.com/v20.0/{ig_user_id}/media",
                    data={
                        "media_type": "REELS",
                        "video_url": public_url,
                        "caption": pub["caption"],
                        "access_token": token,
                    },
                )
                c_resp.raise_for_status()
                creation_id = c_resp.json()["id"]
                p_resp = client.post(
                    f"https://graph.facebook.com/v20.0/{ig_user_id}/media_publish",
                    data={"creation_id": creation_id, "access_token": token},
                )
                p_resp.raise_for_status()
                post_id = p_resp.json()["id"]
                post_url = f"https://www.instagram.com/reel/{post_id}/"

        elif platform == "tiktok":
            token = decrypt_token(acct.get("encrypted_access_token")) or ""
            size = media_path.stat().st_size
            with httpx.Client(timeout=120) as client:
                init_resp = client.post(
                    "https://open.tiktokapis.com/v2/post/publish/video/init/",
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    json={
                        "post_info": {"title": pub["title"][:150], "privacy_level": "SELF_ONLY"},
                        "source_info": {
                            "source": "FILE_UPLOAD",
                            "video_size": size,
                            "chunk_size": size,
                            "total_chunk_count": 1,
                        },
                    },
                )
                init_resp.raise_for_status()
                data = init_resp.json().get("data", {})
                up_url = data["upload_url"]
                pub_token_id = data["publish_id"]
                with open(media_path, "rb") as vf:
                    put_resp = client.put(
                        up_url,
                        headers={
                            "Content-Type": "video/mp4",
                            "Content-Range": f"bytes 0-{size-1}/{size}",
                        },
                        content=vf.read(),
                    )
                    put_resp.raise_for_status()
                post_id = pub_token_id
                post_url = "https://www.tiktok.com/"

        if not post_id:
            raise RuntimeError("Platform did not return a confirmed post ID.")

        with db_session() as conn:
            conn.execute(
                """
                UPDATE publish_queue
                SET status = 'published', platform_post_id = ?, platform_post_url = ?,
                    upload_progress = 100, error_message = NULL, published_at = ?
                WHERE id = ?
                """,
                (post_id, post_url, utc_now_iso(), pub_id),
            )
        log_activity("info", "publishing", f"Published '{pub['title']}' to {platform} (ID={post_id})")
        progress_cb(100.0, f"Published to {platform}")
        return {"status": "published", "post_id": post_id, "post_url": post_url}

    except Exception as exc:
        with db_session() as conn:
            conn.execute(
                "UPDATE publish_queue SET status = 'failed', error_message = ?, upload_progress = 0 WHERE id = ?",
                (str(exc), pub_id),
            )
        log_activity("error", "publishing", f"Publish to {platform} failed: {exc}")
        raise
