export type NavTab =
  | 'dashboard'
  | 'upload'
  | 'analyzer'
  | 'shorts'
  | 'longform'
  | 'discovery'
  | 'publishing'
  | 'analytics'
  | 'accounts'
  | 'settings';

export interface AuthorizationStatus {
  mode: 'manual' | 'approval' | 'autonomous';
  is_authorized: boolean;
  emergency_stopped: boolean;
  started_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  remaining_seconds: number;
  expired: boolean;
  reason: string;
}

export interface JobItem {
  id: string;
  job_type: string;
  target_id: string;
  status: 'queued' | 'running' | 'paused' | 'completed' | 'failed' | 'cancelled';
  progress: number;
  stage_message: string;
  attempts: number;
  max_attempts: number;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface VideoItem {
  file_path?: string;
  id: string;
  title: string;
  filename: string;
  source_type: string;
  source_url: string | null;
  rights_verified: number;
  rights_details: Record<string, any>;
  duration_seconds: number;
  width: number;
  height: number;
  fps: number;
  file_size_bytes: number;
  format: string;
  status: string;
  error_message: string | null;
  created_at: string;
}

export interface HighlightItem {
  id: string;
  video_id: string;
  start_time: number;
  end_time: number;
  duration: number;
  transcript: string;
  category: string;
  ai_score: number;
  reason: string;
  suggested_title: string;
  suggested_editing_style: string;
  hook_type: string;
  youtube_boost_score: number;
  comment_refs_count: number;
  selected_for_cycle: number;
  criteria_scores?: Record<string, number>;
  narrative_breakdown?: Record<string, string>;
  weaknesses?: string[];
  recommended_improvements?: string[];
  hard_rejected?: number;
  rejection_reason?: string;
}

export interface YouTubeIntel {
  youtube_id: string;
  title: string;
  channel_title: string;
  description: string;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  license_status: string;
  reuse_permitted: boolean | number;
  retention_available: boolean | number;
  retention_note: string;
  heatmap: Array<{
    bucket_start: number;
    bucket_end: number;
    mentions: number;
    weighted_score: number;
    sample_comments: string[];
  }>;
  extracted_timestamps: Array<{
    seconds: number;
    timestamp: string;
    comment_text: string;
    likes: number;
    sentiment: number;
  }>;
}

export interface ShotItem {
  shot_index: number;
  source_start: number;
  source_end: number;
  clip_start: number;
  clip_end: number;
  duration: number;
  selected_visual: string;
  speaker_id: string;
  transcript_segment: string;
  reason: string;
  narrative_purpose: string;
  crop_mode: string;
  transition: string;
  is_cutaway: boolean;
}

export interface SubtitleCue {
  id: number;
  start: number;
  end: number;
  text: string;
  speaker?: string;
  uncertain?: boolean;
}

export interface ClipItem {
  id: string;
  video_id: string;
  highlight_id: string | null;
  cycle_id: string;
  clip_index: number;
  purpose: string;
  title: string;
  title_alternatives: string[];
  caption: string;
  description: string;
  hashtags: string[];
  keywords: string[];
  cover_text: string;
  platform_metadata: Record<string, any>;
  start_time: number;
  end_time: number;
  duration: number;
  editing_style: string;
  subtitle_preset: string;
  subtitle_config: Record<string, any>;
  subtitle_cues?: SubtitleCue[];
  shot_plan?: ShotItem[];
  quality_report?: Record<string, any>;
  editing_rationale?: string;
  narrative_breakdown?: Record<string, string>;
  criteria_scores?: Record<string, number>;
  language: string;
  preview_url: string | null;
  thumbnail_url: string | null;
  status: string;
  error_message: string | null;
  created_at: string;
}

export interface LongformProject {
  id: string;
  video_id: string;
  target_bracket: string;
  actual_duration: number;
  title: string;
  title_alternatives: string[];
  description: string;
  seo_keywords: string[];
  hashtags: string[];
  chapters: Array<{ timestamp: string; seconds: number; title: string }>;
  pinned_comment: string;
  preview_url: string | null;
  thumbnail_url: string | null;
  status: string;
  error_message: string | null;
  created_at: string;
}

export interface DiscoveryItem {
  id: string;
  source_id: string;
  platform: string;
  title: string;
  channel_name: string;
  url: string;
  niche: string;
  license_info: string;
  reuse_permitted: number;
  clipping_potential_score: number;
  reason: string;
  status: string;
}

export interface PublishItem {
  id: string;
  clip_id: string | null;
  longform_id: string | null;
  platform: string;
  title: string;
  caption: string;
  status: string;
  platform_post_id: string | null;
  platform_post_url: string | null;
  upload_progress: number;
  attempts: number;
  error_message: string | null;
  export_bundle_path: string | null;
  created_at: string;
  published_at: string | null;
}

export interface SocialAccount {
  id: string;
  platform: string;
  account_name: string;
  account_id: string;
  scopes: string;
  token_expires_at: string | null;
  status: string;
  connected_at: string | null;
}
