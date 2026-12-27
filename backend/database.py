"""SQLite database initialization, thread-safe connection helper, and token encryption."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

from cryptography.fernet import Fernet

from backend.config import settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_or_create_fernet() -> Fernet:
    key_str = settings.token_encryption_key.strip()
    if not key_str:
        settings.ensure_directories()
        key_file = settings.storage_dir / ".secret_key"
        if key_file.exists():
            key_str = key_file.read_text(encoding="utf-8").strip()
        else:
            key_str = Fernet.generate_key().decode("utf-8")
            key_file.write_text(key_str, encoding="utf-8")
    return Fernet(key_str.encode("utf-8"))


def encrypt_token(plain: Optional[str]) -> Optional[str]:
    if not plain:
        return None
    f = _get_or_create_fernet()
    return f.encrypt(plain.encode("utf-8")).decode("utf-8")


def decrypt_token(cipher: Optional[str]) -> Optional[str]:
    if not cipher:
        return None
    f = _get_or_create_fernet()
    return f.decrypt(cipher.encode("utf-8")).decode("utf-8")


def get_connection() -> sqlite3.Connection:
    settings.ensure_directories()
    db_path = settings.db_file
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session() -> Generator[sqlite3.Connection, None, None]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_path TEXT,
    audio_path TEXT,
    source_type TEXT NOT NULL DEFAULT 'upload',
    source_url TEXT,
    rights_verified INTEGER NOT NULL DEFAULT 1,
    rights_details_json TEXT DEFAULT '{}',
    duration_seconds REAL DEFAULT 0,
    width INTEGER DEFAULT 0,
    height INTEGER DEFAULT 0,
    fps REAL DEFAULT 0,
    file_size_bytes INTEGER DEFAULT 0,
    format TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'uploaded',
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS upload_sessions (
    upload_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    total_size INTEGER NOT NULL,
    chunk_size INTEGER NOT NULL,
    total_chunks INTEGER NOT NULL,
    received_chunks_json TEXT NOT NULL DEFAULT '[]',
    temp_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'in_progress',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transcripts (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL UNIQUE,
    language TEXT DEFAULT 'en',
    full_text TEXT NOT NULL DEFAULT '',
    segments_json TEXT NOT NULL DEFAULT '[]',
    chunk_count INTEGER DEFAULT 1,
    engine_used TEXT DEFAULT 'faster-whisper',
    created_at TEXT NOT NULL,
    FOREIGN KEY(video_id) REFERENCES videos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scenes (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    scene_index INTEGER NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    motion_score REAL DEFAULT 0,
    face_count INTEGER DEFAULT 0,
    avg_brightness REAL DEFAULT 0,
    face_boxes_json TEXT DEFAULT '[]',
    description TEXT DEFAULT '',
    FOREIGN KEY(video_id) REFERENCES videos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS highlights (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    duration REAL NOT NULL,
    transcript TEXT NOT NULL,
    category TEXT NOT NULL,
    ai_score REAL NOT NULL,
    reason TEXT NOT NULL,
    suggested_title TEXT NOT NULL,
    suggested_editing_style TEXT NOT NULL DEFAULT 'podcast',
    hook_type TEXT NOT NULL DEFAULT 'strong_hook',
    youtube_boost_score REAL DEFAULT 0,
    comment_refs_count INTEGER DEFAULT 0,
    selected_for_cycle INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY(video_id) REFERENCES videos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS youtube_intel (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL UNIQUE,
    youtube_id TEXT NOT NULL,
    title TEXT DEFAULT '',
    channel_title TEXT DEFAULT '',
    description TEXT DEFAULT '',
    view_count INTEGER,
    like_count INTEGER,
    comment_count INTEGER,
    license_status TEXT DEFAULT 'unknown',
    reuse_permitted INTEGER DEFAULT 0,
    retention_available INTEGER DEFAULT 0,
    retention_note TEXT DEFAULT '',
    heatmap_json TEXT DEFAULT '[]',
    comments_json TEXT DEFAULT '[]',
    extracted_timestamps_json TEXT DEFAULT '[]',
    fetched_at TEXT NOT NULL,
    FOREIGN KEY(video_id) REFERENCES videos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    highlight_id TEXT,
    cycle_id TEXT NOT NULL,
    clip_index INTEGER NOT NULL,
    purpose TEXT NOT NULL DEFAULT 'hook_highlight',
    title TEXT NOT NULL,
    title_alternatives_json TEXT DEFAULT '[]',
    caption TEXT DEFAULT '',
    description TEXT DEFAULT '',
    hashtags_json TEXT DEFAULT '[]',
    keywords_json TEXT DEFAULT '[]',
    cover_text TEXT DEFAULT '',
    platform_metadata_json TEXT DEFAULT '{}',
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    duration REAL NOT NULL,
    editing_style TEXT NOT NULL DEFAULT 'podcast',
    subtitle_preset TEXT NOT NULL DEFAULT 'viral_podcast',
    subtitle_config_json TEXT DEFAULT '{}',
    language TEXT NOT NULL DEFAULT 'en',
    raw_clip_path TEXT,
    edited_clip_path TEXT,
    subtitle_ass_path TEXT,
    subtitle_srt_path TEXT,
    thumbnail_path TEXT,
    export_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(video_id) REFERENCES videos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS longform_projects (
    id TEXT PRIMARY KEY,
    video_id TEXT NOT NULL,
    target_bracket TEXT NOT NULL DEFAULT '10-20',
    actual_duration REAL DEFAULT 0,
    title TEXT NOT NULL,
    title_alternatives_json TEXT DEFAULT '[]',
    description TEXT DEFAULT '',
    seo_keywords_json TEXT DEFAULT '[]',
    hashtags_json TEXT DEFAULT '[]',
    chapters_json TEXT DEFAULT '[]',
    pinned_comment TEXT DEFAULT '',
    selected_sections_json TEXT DEFAULT '[]',
    editing_config_json TEXT DEFAULT '{}',
    output_path TEXT,
    thumbnail_path TEXT,
    subtitle_path TEXT,
    export_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(video_id) REFERENCES videos(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    payload_json TEXT DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    progress REAL DEFAULT 0,
    stage_message TEXT DEFAULT 'Queued',
    attempts INTEGER DEFAULT 0,
    max_attempts INTEGER DEFAULT 3,
    error_message TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS social_accounts (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL UNIQUE,
    account_name TEXT DEFAULT '',
    account_id TEXT DEFAULT '',
    scopes TEXT DEFAULT '',
    encrypted_access_token TEXT,
    encrypted_refresh_token TEXT,
    token_expires_at TEXT,
    status TEXT NOT NULL DEFAULT 'disconnected',
    metadata_json TEXT DEFAULT '{}',
    connected_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publishing_authorization (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL DEFAULT 'approval',
    is_authorized INTEGER NOT NULL DEFAULT 0,
    emergency_stopped INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    expires_at TEXT,
    revoked_at TEXT,
    reason TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS publish_queue (
    id TEXT PRIMARY KEY,
    clip_id TEXT,
    longform_id TEXT,
    platform TEXT NOT NULL,
    account_id TEXT,
    content_hash TEXT NOT NULL,
    title TEXT NOT NULL,
    caption TEXT DEFAULT '',
    metadata_json TEXT DEFAULT '{}',
    media_path TEXT NOT NULL,
    thumbnail_path TEXT,
    status TEXT NOT NULL DEFAULT 'pending_approval',
    scheduled_for TEXT,
    platform_post_id TEXT,
    platform_post_url TEXT,
    upload_progress REAL DEFAULT 0,
    attempts INTEGER DEFAULT 0,
    error_message TEXT,
    export_bundle_path TEXT,
    created_at TEXT NOT NULL,
    published_at TEXT
);

CREATE TABLE IF NOT EXISTS analytics_metrics (
    id TEXT PRIMARY KEY,
    publish_id TEXT,
    platform TEXT NOT NULL,
    content_id TEXT NOT NULL,
    content_type TEXT NOT NULL DEFAULT 'short',
    views INTEGER DEFAULT 0,
    likes INTEGER DEFAULT 0,
    comments INTEGER DEFAULT 0,
    shares INTEGER DEFAULT 0,
    avg_view_duration_sec REAL,
    retention_pct REAL,
    subscriber_delta INTEGER DEFAULT 0,
    engagement_rate REAL DEFAULT 0,
    editing_style TEXT DEFAULT '',
    subtitle_preset TEXT DEFAULT '',
    hook_type TEXT DEFAULT '',
    duration_sec REAL DEFAULT 0,
    topic_category TEXT DEFAULT '',
    data_source TEXT NOT NULL DEFAULT 'api',
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learning_insights (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    key TEXT NOT NULL,
    score_multiplier REAL NOT NULL DEFAULT 1.0,
    sample_count INTEGER NOT NULL DEFAULT 0,
    avg_engagement REAL NOT NULL DEFAULT 0,
    summary TEXT DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(category, key)
);

CREATE TABLE IF NOT EXISTS discovery_items (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL DEFAULT 'youtube',
    title TEXT NOT NULL,
    channel_name TEXT DEFAULT '',
    url TEXT NOT NULL,
    niche TEXT NOT NULL DEFAULT 'general',
    license_info TEXT DEFAULT '',
    reuse_permitted INTEGER NOT NULL DEFAULT 0,
    clipping_potential_score REAL DEFAULT 0,
    reason TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'recommended',
    metadata_json TEXT DEFAULT '{}',
    discovered_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    category TEXT NOT NULL DEFAULT 'system',
    message TEXT NOT NULL,
    details_json TEXT DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_highlights_video ON highlights(video_id);
CREATE INDEX IF NOT EXISTS idx_clips_video ON clips(video_id);
CREATE INDEX IF NOT EXISTS idx_publish_status ON publish_queue(status);
CREATE INDEX IF NOT EXISTS idx_publish_hash ON publish_queue(content_hash, platform);
"""

DEFAULT_APP_SETTINGS: Dict[str, Any] = {
    "daily_shorts_target": 3,
    "preferred_min_duration": 25,
    "preferred_max_duration": 75,
    "extended_max_duration": 120,
    "default_editing_style": "podcast",
    "default_subtitle_preset": "viral_podcast",
    "default_language": "en",
    "preferred_categories": ["educational", "podcast", "storytelling", "tech", "motivation"],
    "publishing_platforms": ["youtube", "instagram", "snapchat"],
    "publishing_hours": {"start": 9, "end": 22},
    "approval_mode": "approval",
    "video_quality": "1080p",
    "chunk_seconds": 600,
    "max_workers": 2,
    "global_paused": False,
}


MIGRATION_COLUMNS: List[tuple[str, str, str]] = [
    ("videos", "content_domain", "TEXT DEFAULT 'general'"),
    ("videos", "timeline_json", "TEXT DEFAULT '[]'"),
    ("videos", "speakers_json", "TEXT DEFAULT '[]'"),
    ("scenes", "visual_type", "TEXT DEFAULT 'general'"),
    ("scenes", "object_boxes_json", "TEXT DEFAULT '[]'"),
    ("scenes", "layout_type", "TEXT DEFAULT 'single'"),
    ("highlights", "criteria_scores_json", "TEXT DEFAULT '{}'"),
    ("highlights", "narrative_breakdown_json", "TEXT DEFAULT '{}'"),
    ("highlights", "weaknesses_json", "TEXT DEFAULT '[]'"),
    ("highlights", "improvements_json", "TEXT DEFAULT '[]'"),
    ("highlights", "hard_rejected", "INTEGER DEFAULT 0"),
    ("highlights", "rejection_reason", "TEXT DEFAULT ''"),
    ("clips", "shot_plan_json", "TEXT DEFAULT '[]'"),
    ("clips", "quality_report_json", "TEXT DEFAULT '{}'"),
    ("clips", "editing_rationale", "TEXT DEFAULT ''"),
    ("clips", "narrative_breakdown_json", "TEXT DEFAULT '{}'"),
    ("clips", "criteria_scores_json", "TEXT DEFAULT '{}'"),
    ("clips", "subtitle_cues_json", "TEXT DEFAULT '[]'"),
    ("analytics_metrics", "saves", "INTEGER DEFAULT 0"),
    ("analytics_metrics", "opening_style", "TEXT DEFAULT 'speaker_first'"),
    ("analytics_metrics", "editing_density", "TEXT DEFAULT 'medium'"),
    ("analytics_metrics", "narrative_structure", "TEXT DEFAULT 'hook_context_payoff'"),
]


def _apply_migrations(conn: sqlite3.Connection) -> None:
    existing_cache: Dict[str, set[str]] = {}
    for table, col, col_def in MIGRATION_COLUMNS:
        if table not in existing_cache:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            existing_cache[table] = cols
        if col not in existing_cache[table]:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
            existing_cache[table].add(col)


def init_db() -> None:
    """Create tables, apply schema migrations, seed default authorization state, accounts, and settings."""
    with db_session() as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(SCHEMA_SQL)
        _apply_migrations(conn)
        now = utc_now_iso()

        # Seed publishing_authorization singleton
        conn.execute(
            """
            INSERT OR IGNORE INTO publishing_authorization
            (id, mode, is_authorized, emergency_stopped, reason)
            VALUES (1, 'approval', 0, 0, 'Not yet authorized for current 12-hour session')
            """
        )

        # Seed social platforms
        for plat in ["youtube", "instagram", "tiktok", "snapchat"]:
            status = "export_only" if plat == "snapchat" else "disconnected"
            conn.execute(
                """
                INSERT OR IGNORE INTO social_accounts (id, platform, status, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (f"acct_{plat}", plat, status, now),
            )

        # Seed default settings
        for key, val in DEFAULT_APP_SETTINGS.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO app_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, json.dumps(val), now),
            )

        # Crash recovery: any job left 'running' on restart becomes 'queued' (if attempts < max_attempts)
        conn.execute(
            """
            UPDATE jobs
            SET status = CASE WHEN attempts < max_attempts THEN 'queued' ELSE 'failed' END,
                stage_message = CASE WHEN attempts < max_attempts THEN 'Recovered after restart' ELSE 'Failed after max attempts before restart' END,
                error_message = CASE WHEN attempts >= max_attempts THEN 'Interrupted during previous run' ELSE error_message END
            WHERE status = 'running'
            """
        )


def log_activity(level: str, category: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
    try:
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO activity_logs (timestamp, level, category, message, details_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (utc_now_iso(), level, category, message, json.dumps(details or {})),
            )
    except Exception:
        pass


def get_app_setting(key: str, default: Any = None) -> Any:
    with db_session() as conn:
        row = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
        if row:
            return json.loads(row["value_json"])
    return default


def get_all_app_settings() -> Dict[str, Any]:
    result = dict(DEFAULT_APP_SETTINGS)
    with db_session() as conn:
        rows = conn.execute("SELECT key, value_json FROM app_settings").fetchall()
        for r in rows:
            result[r["key"]] = json.loads(r["value_json"])
    return result


def set_app_setting(key: str, value: Any) -> None:
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
            """,
            (key, json.dumps(value), utc_now_iso()),
        )
