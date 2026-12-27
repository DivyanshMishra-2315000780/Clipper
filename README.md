# Clipper development branch

The local editor still uses the ClipForge AI name. See [project status](docs/PROJECT_STATUS.md), [verification](docs/TEST_RESULTS.md) and the [master specification](CLIPPER_MASTER_IMPLEMENTATION_PROMPT.md) for release evidence.

## Safe local preview on Windows

From the project root, with Python dependencies installed and a working frontend/node_modules, run these in two PowerShell terminals. With a fresh checkout install requirements.txt in a new venv and run npm ci under frontend first.

```powershell
.\.venv\Scripts\python.exe -m backend.sandbox
```

```powershell
npm.cmd --prefix frontend run dev -- --strictPort
```

Open http://127.0.0.1:5173. Stop both processes with Ctrl+C. Every sandbox launch keeps a new database, configuration and media directory under .tmp. It ignores the project .env and uses the existing local faster-whisper-tiny directory if present. No download of missing model weights is attempted there. Use synthetic media and keep provider settings empty.

External posts remain drafts. The local session gate permits a Snapchat export bundle. Timed transfers are rejected until a due dispatcher is available. Uploads require separate rights verification. URL downloading is off by default. Analytics show latest counters per post and manual comparisons do not affect editing.

The separate PostgreSQL tenant API has no public login or production deployment. Its setup and limitations are in [the tenant runbook](docs/TENANT_RUNBOOK.md).

## Local editing capabilities

- **Local Video Upload & Chunked Resume**: Supports MP4, MOV, MKV, WebM, AVI, multi-file uploads, resumable chunked uploads (`>10MB`), cancel/retry/delete, and organized local storage folders (`storage/originals`, `audio`, `transcripts`, `clips`, `subtitles`, `thumbnails`, `exports`, `longform`, `chunks`, `broll`).
- **YouTube URL & Comment Intelligence**: Checks available license metadata and captures ownership assertions, extracts timestamp references from viewer comments, builds a timestamp popularity heatmap, and cross-references comments with AI highlights without fabricating inaccessible retention stats.
- **AI Video Intelligence Engine**: Chunked `faster-whisper` transcription with word-level timestamps, PySceneDetect scene boundaries, OpenCV face/motion tracking, 10 highlight categories, sentence-boundary snapping, and optional multimodal LLM refinement (OpenAI, Gemini, Anthropic, or OpenAI-compatible).
- **Short-Form Clipping & Editing Engine**: Generates 3 distinct non-overlapping Shorts per cycle, 9:16 face-tracked vertical framing, silence removal/jump cuts, dynamic zoom, color grading, noise reduction, `-14 LUFS` loudness normalization, and ducked background music.
- **Animated Word-by-Word Subtitle Engine**: 5 presets (`Viral Podcast`, `Gaming`, `Cinematic`, `Minimal Professional`, `High-Energy Entertainment`) with English, Hindi, Hinglish, and mixed speech support plus face-safe placement.
- **Long-Form YouTube Studio**: Reconstructs coherent 7–10, 10–20, or 20–40 minute edits without artificial padding, including intro/outro slates, chapters, timestamps, SEO metadata, and pinned comments.

## Existing library

The legacy start.bat and run.py commands initialize the configured SQLite database and can recover existing jobs. Only use them when you intend to operate on that library. Keep credentials outside Git. Do not expose the local server publicly.

Build the separate workspace screen with `npm.cmd --prefix frontend run build:tenant`. See [tenant sign-in setup](docs/TENANT_RUNBOOK.md) and [isolated test instructions](docs/verification/gate-2-login.md).
