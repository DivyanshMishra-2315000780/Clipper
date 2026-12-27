"""Configuration management for ClipForge AI.

Keeps all API keys and OAuth secrets server-side in environment variables / .env.
Provides masked inspection and safe updates from the Settings UI.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List
from dotenv import dotenv_values, load_dotenv, set_key
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = Path(os.environ.get("CLIPPER_ENV_FILE", PROJECT_ROOT / ".env")).resolve()

if ENV_PATH.exists():
    load_dotenv(ENV_PATH, override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="ClipForge AI", alias="APP_NAME")
    app_env: str = Field(default="local", alias="APP_ENV")
    backend_host: str = Field(default="127.0.0.1", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    frontend_port: int = Field(default=5173, alias="FRONTEND_PORT")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        alias="CORS_ORIGINS",
    )

    storage_root: str = Field(default="./storage", alias="STORAGE_ROOT")
    database_path: str = Field(default="./storage/clipforge.db", alias="DATABASE_PATH")
    token_encryption_key: str = Field(default="", alias="TOKEN_ENCRYPTION_KEY")

    allow_youtube_downloads: bool = False
    whisper_model: str = Field(default="base", alias="WHISPER_MODEL")
    whisper_device: str = Field(default="auto", alias="WHISPER_DEVICE")
    whisper_compute_type: str = Field(default="auto", alias="WHISPER_COMPUTE_TYPE")
    processing_chunk_seconds: int = Field(default=600, alias="PROCESSING_CHUNK_SECONDS")
    max_workers: int = Field(default=2, alias="MAX_WORKERS")
    default_video_quality: str = Field(default="1080p", alias="DEFAULT_VIDEO_QUALITY")

    llm_provider: str = Field(default="local_heuristic", alias="LLM_PROVIDER")
    llm_model: str = Field(default="", alias="LLM_MODEL")
    ollama_base_url: str = Field(default="http://127.0.0.1:11434", alias="OLLAMA_BASE_URL")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    anthropic_api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")

    thumbnail_provider: str = Field(default="frame_studio", alias="THUMBNAIL_PROVIDER")
    youtube_api_key: str = Field(default="", alias="YOUTUBE_API_KEY")

    youtube_client_id: str = Field(default="", alias="YOUTUBE_CLIENT_ID")
    youtube_client_secret: str = Field(default="", alias="YOUTUBE_CLIENT_SECRET")
    youtube_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/api/accounts/oauth/youtube/callback",
        alias="YOUTUBE_REDIRECT_URI",
    )

    instagram_client_id: str = Field(default="", alias="INSTAGRAM_CLIENT_ID")
    instagram_client_secret: str = Field(default="", alias="INSTAGRAM_CLIENT_SECRET")
    instagram_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/api/accounts/oauth/instagram/callback",
        alias="INSTAGRAM_REDIRECT_URI",
    )

    tiktok_client_key: str = Field(default="", alias="TIKTOK_CLIENT_KEY")
    tiktok_client_secret: str = Field(default="", alias="TIKTOK_CLIENT_SECRET")
    tiktok_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/api/accounts/oauth/tiktok/callback",
        alias="TIKTOK_REDIRECT_URI",
    )

    snapchat_client_id: str = Field(default="", alias="SNAPCHAT_CLIENT_ID")
    snapchat_client_secret: str = Field(default="", alias="SNAPCHAT_CLIENT_SECRET")
    snapchat_redirect_uri: str = Field(
        default="http://127.0.0.1:8000/api/accounts/oauth/snapchat/callback",
        alias="SNAPCHAT_REDIRECT_URI",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def storage_dir(self) -> Path:
        p = Path(self.storage_root)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return p.resolve()

    @property
    def db_file(self) -> Path:
        p = Path(self.database_path)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        return p.resolve()

    def ensure_directories(self) -> Dict[str, Path]:
        root = self.storage_dir
        dirs = {
            "root": root,
            "originals": root / "originals",
            "audio": root / "audio",
            "music": root / "audio" / "music",
            "transcripts": root / "transcripts",
            "clips": root / "clips",
            "subtitles": root / "subtitles",
            "thumbnails": root / "thumbnails",
            "exports": root / "exports",
            "longform": root / "longform",
            "chunks": root / "chunks",
            "broll": root / "broll",
            "logs": root / "logs",
            "models": root / "models",
        }
        for path in dirs.values():
            path.mkdir(parents=True, exist_ok=True)
        # Keep HuggingFace / Whisper model cache & temp files inside storage root (avoids filling C: drive)
        cache_dir = root / ".cache"
        tmp_dir = root / ".tmp"
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_HOME", str(cache_dir / "huggingface"))
        os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(cache_dir / "huggingface" / "hub"))
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ["TMP"] = str(tmp_dir)
        os.environ["TEMP"] = str(tmp_dir)
        return dirs


settings = Settings()

SECRET_ENV_KEYS = {
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "ANTHROPIC_API_KEY",
    "YOUTUBE_API_KEY",
    "YOUTUBE_CLIENT_ID",
    "YOUTUBE_CLIENT_SECRET",
    "INSTAGRAM_CLIENT_ID",
    "INSTAGRAM_CLIENT_SECRET",
    "TIKTOK_CLIENT_KEY",
    "TIKTOK_CLIENT_SECRET",
    "SNAPCHAT_CLIENT_ID",
    "SNAPCHAT_CLIENT_SECRET",
    "TOKEN_ENCRYPTION_KEY",
}


def mask_secret(val: str) -> str:
    if not val:
        return ""
    return "********"


def get_masked_env_status() -> Dict[str, Any]:
    """Return non-sensitive config and masked indicator for secrets."""
    current = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    status: Dict[str, Any] = {}
    for key in SECRET_ENV_KEYS:
        val = os.getenv(key) or current.get(key) or ""
        status[key] = {
            "configured": bool(val.strip()),
            "masked": mask_secret(val.strip()),
        }
    return status


def update_env_values(updates: Dict[str, str]) -> None:
    """Persist safe configuration or API keys to .env and current process env."""
    if not ENV_PATH.exists():
        example = PROJECT_ROOT / ".env.example"
        if example.exists():
            ENV_PATH.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            ENV_PATH.write_text("", encoding="utf-8")

    for k, v in updates.items():
        if v is None:
            continue
        clean_k = k.strip().upper()
        clean_v = str(v).strip()
        # Ignore masked placeholders accidentally sent back by UI
        if clean_k in SECRET_ENV_KEYS and "*" in clean_v and len(clean_v) >= 6:
            continue
        set_key(str(ENV_PATH), clean_k, clean_v)
        os.environ[clean_k] = clean_v

    # Reload global settings attributes dynamically
    refreshed = Settings()
    for name in Settings.model_fields:
        setattr(settings, name, getattr(refreshed, name))
    settings.ensure_directories()
