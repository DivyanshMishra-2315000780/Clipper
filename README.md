# ClipForge AI — Personal Autonomous AI Video Production Studio

ClipForge AI is a local-first Windows application for turning long-form recordings and authorized YouTube videos into edited, subtitled vertical Shorts (Instagram Reels, YouTube Shorts, Snapchat Spotlight, TikTok) and reconstructed 7–40 minute long-form YouTube videos.

## Core Capabilities

- **Local Video Upload & Chunked Resume**: Supports MP4, MOV, MKV, WebM, AVI, multi-file uploads, resumable chunked uploads (`>10MB`), cancel/retry/delete, and organized local storage folders (`storage/originals`, `audio`, `transcripts`, `clips`, `subtitles`, `thumbnails`, `exports`, `longform`, `chunks`, `broll`).
- **YouTube URL & Comment Intelligence**: Verifies video license & accessibility (Creative Commons or user-confirmed permission), extracts timestamp references from viewer comments, builds a timestamp popularity heatmap, and cross-references comments with AI highlights without fabricating inaccessible retention stats.
- **AI Video Intelligence Engine**: Chunked `faster-whisper` transcription with word-level timestamps, PySceneDetect scene boundaries, OpenCV face/motion tracking, 10 highlight categories, sentence-boundary snapping, and optional multimodal LLM refinement (OpenAI, Gemini, Anthropic, or OpenAI-compatible).
- **Short-Form Clipping & Editing Engine**: Generates 3 distinct non-overlapping Shorts per cycle, 9:16 face-tracked vertical framing, silence removal/jump cuts, dynamic zoom, color grading, noise reduction, `-14 LUFS` loudness normalization, and ducked background music.
- **Animated Word-by-Word Subtitle Engine**: 5 presets (`Viral Podcast`, `Gaming`, `Cinematic`, `Minimal Professional`, `High-Energy Entertainment`) with English, Hindi, Hinglish, and mixed speech support plus face-safe placement.
- **Long-Form YouTube Studio**: Reconstructs coherent 7–10, 10–20, or 20–40 minute edits without artificial padding, including intro/outro slates, chapters, timestamps, SEO metadata, and pinned comments.
- **12-Hour Publishing Authorization & OAuth 2.0**: Application-level 12-hour publishing session gate, Manual / Approval-based / Autonomous modes, global Pause, Emergency Stop Publishing, official OAuth 2.0 flows for YouTube/Instagram/TikTok, and automatic export-ready bundles for Snapchat Spotlight.
- **Performance Analytics & Learning Loop**: Tracks genuine recorded/synced post metrics and feeds engagement multipliers back into future highlight scoring.

## Quick Start (Windows)

1. Double-click `start.bat` (or run `.\start.bat` from PowerShell/CMD).
2. `start.bat` checks Python, Node.js, FFmpeg, installs dependencies into `.venv`, initializes SQLite (`storage/clipforge.db`), creates storage folders, and starts FastAPI + React.
3. Open `http://127.0.0.1:5173` in your browser.

## Configuring API Keys & Social OAuth Credentials

Copy `.env.example` to `.env` (created automatically on first start) or configure values inside the **Settings** tab in the dashboard. All secrets remain server-side in `.env`.

- **Core workflow (upload, transcribe, analyze, edit, subtitles, thumbnails, export)** works **locally without any paid API keys** (`LLM_PROVIDER=local_heuristic`).
- **External AI (Optional)**: Set `LLM_PROVIDER` (`openai`, `gemini`, `anthropic`, `openai_compatible`) and the matching API key (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`).
- **YouTube Data API v3 (Optional)**: Set `YOUTUBE_API_KEY` for official comment & Creative Commons discovery queries.
- **OAuth 2.0 Direct Publishing (Optional)**:
  - YouTube: `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` (Google Cloud Console -> YouTube Data API v3 -> redirect URI `http://127.0.0.1:8000/api/accounts/oauth/youtube/callback`)
  - Instagram: `INSTAGRAM_CLIENT_ID`, `INSTAGRAM_CLIENT_SECRET` (Meta Developer App -> Instagram Graph API)
  - TikTok: `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` (TikTok Developer Portal -> Content Posting API)
  - Snapchat: Export-ready Spotlight bundles (`spotlight_video.mp4` + `metadata.json` + `cover_thumbnail.jpg`) are generated automatically in `storage/exports/`.
