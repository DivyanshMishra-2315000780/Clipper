"""Pydantic request and response schemas for ClipForge AI REST API."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class YouTubeImportRequest(BaseModel):
    url: str
    confirm_reuse_permission: bool = False
    auto_analyze: bool = True


class ChunkedUploadInitRequest(BaseModel):
    filename: str
    total_size: int = Field(gt=0, le=1024**4)
    chunk_size: int = Field(default=5 * 1024 * 1024, gt=0, le=64 * 1024**2)


class AnalyzeRequest(BaseModel):
    language: Optional[str] = None
    chunk_seconds: Optional[int] = None
    include_vision: bool = True
    force_transcribe: bool = False


class GenerateShortsRequest(BaseModel):
    count: int = Field(default=3, ge=1, le=10)
    editing_style: Optional[str] = None
    subtitle_preset: Optional[str] = None
    language: Optional[str] = None
    min_duration: Optional[int] = Field(default=None, ge=20, le=120)
    max_duration: Optional[int] = Field(default=None, ge=20, le=120)


class UpdateClipRequest(BaseModel):
    title: Optional[str] = None
    caption: Optional[str] = None
    description: Optional[str] = None
    hashtags: Optional[List[str]] = None
    keywords: Optional[List[str]] = None
    cover_text: Optional[str] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    editing_style: Optional[str] = None
    subtitle_preset: Optional[str] = None
    subtitle_config: Optional[Dict[str, Any]] = None
    subtitle_cues: Optional[List[Dict[str, Any]]] = None
    language: Optional[str] = None


class RegenerateClipRequest(BaseModel):
    editing_style: Optional[str] = None
    subtitle_preset: Optional[str] = None
    subtitle_config: Optional[Dict[str, Any]] = None
    subtitle_cues: Optional[List[Dict[str, Any]]] = None
    language: Optional[str] = None
    highlight_id: Optional[str] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None


class GenerateLongformRequest(BaseModel):
    target_bracket: str = Field(default="10-20", pattern="^(7-10|10-20|20-40)$")
    editing_style: str = "educational"
    subtitle_preset: str = "minimal_professional"
    include_subtitles: bool = True
    include_music: bool = True
    language: str = "en"


class AuthorizePublishingRequest(BaseModel):
    mode: str = Field(default="approval", pattern="^(manual|approval|autonomous)$")
    confirmed_by_user: bool = True


class QueuePublishRequest(BaseModel):
    clip_id: Optional[str] = None
    longform_id: Optional[str] = None
    platforms: List[str]
    scheduled_for: Optional[str] = None


class RecordAnalyticsRequest(BaseModel):
    publish_id: Optional[str] = None
    platform: str = Field(pattern="^(youtube|instagram|tiktok|snapchat|facebook)$")
    content_id: str = Field(pattern=r"^\S+$", max_length=256)
    content_type: str = "short"
    views: int = Field(ge=0, le=2**63-1)
    likes: Optional[int] = Field(None, ge=0, le=2**63-1)
    comments: Optional[int] = Field(None, ge=0, le=2**63-1)
    shares: Optional[int] = Field(None, ge=0, le=2**63-1)
    saves: Optional[int] = Field(None, ge=0, le=2**63-1)
    avg_view_duration_sec: Optional[float] = None
    retention_pct: Optional[float] = None
    subscriber_delta: int = 0
    editing_style: str = ""
    subtitle_preset: str = ""
    hook_type: str = ""
    duration_sec: float = 0
    topic_category: str = ""
    opening_style: str = "speaker_first"
    editing_density: str = "medium"
    narrative_structure: str = "hook_context_payoff"


class DiscoveryFeedbackRequest(BaseModel):
    status: str = Field(pattern="^(saved|rejected|imported)$")


class DiscoveryRefreshRequest(BaseModel):
    niches: Optional[List[str]] = None


class SettingsUpdateRequest(BaseModel):
    app_settings: Optional[Dict[str, Any]] = None
    env_updates: Optional[Dict[str, str]] = None
