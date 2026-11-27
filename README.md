# AI Content Crew 🎬

Multi-agent AI system that automates short-form video production, review, publishing, analytics, and strategy. Runs 100% free on local hardware.

## 6 Bots

| Bot | Name  | Role |
|-----|-------|------|
| 1   | Eddie | Video Editor — crop, captions, audio, effects (FFmpeg + faster-whisper) |
| 2   | Quinn | Quality Reviewer — scores 1-10, pass/reject gate (Llama + LLaVA) |
| 3   | Max   | Content Writer — titles, captions, hashtags, A/B variations (Llama) |
| 4   | Dash  | Publisher — YouTube Shorts + Facebook Reels upload |
| 5   | Nova  | Strategist — analytics, trends, content calendar, learning loop |
| 6   | Chief | Manager — orchestrates everything, reports, dashboard |

## Pipeline

```
queue/  →  Eddie (edit)  →  Quinn (review)  →  Max (write)  →  Dash (publish)  →  Nova (track)
              ↑               ↓ (rejected)
              └───────────────┘  (fix & retry)
```

## Hardware Target

- Acer ANV15-51: 8GB RAM, RTX 4050 (6GB VRAM), i5 13th Gen
- Sequential model loading — one AI model at a time

## Quick Start

### 1. Install Prerequisites

```bash
# Install Ollama (https://ollama.ai)
# Install FFmpeg (https://ffmpeg.org/download.html)

# Pull AI models
ollama pull llama3.1:8b
ollama pull llava
```

### 2. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure

```bash
# Copy env template and fill in your API keys
cp .env.example .env
```

Required for publishing:
- **YouTube**: Google Cloud Console → YouTube Data API v3 → OAuth credentials
- **Facebook**: Meta for Developers → Graph API → Page Access Token

### 4. Run

```bash
# Start the full pipeline (file watcher + scheduler)
python -m core.orchestrator

# Or start just the dashboard
python -m dashboard.app
```

### 5. Use

1. Drop a video file into the `queue/` folder
2. Chief detects it and runs it through all bots
3. Open `http://127.0.0.1:8000` for the dashboard
4. Approve or reject at the approval gate
5. Published videos get tracked after 48 hours

## Project Structure

```
├── core/
│   ├── orchestrator.py     # Main entry point — file watcher + scheduler
│   ├── database.py         # SQLite: jobs, scores, analytics, reports
│   ├── config.py           # All settings from .env
│   ├── brand_profile.py    # Shared tone/style rules for all bots
│   ├── model_manager.py    # Sequential GPU loading (one model at a time)
│   └── logger.py           # Centralized logging
├── bots/
│   ├── editor/             # Bot 1 — FFmpeg pipeline
│   ├── reviewer/           # Bot 2 — Quality scoring + LLaVA vision
│   ├── writer/             # Bot 3 — Llama content generation
│   ├── publisher/          # Bot 4 — YouTube + Facebook APIs
│   ├── strategist/         # Bot 5 — Analytics + insights + calendar
│   └── manager/            # Bot 6 — Orchestration + monitoring + commands
├── dashboard/
│   ├── app.py              # FastAPI server
│   ├── templates/          # HTML pages
│   └── static/             # CSS + JS
├── queue/                  # Drop raw videos here
├── output/                 # Edited videos
├── approved/               # Approved for publishing
└── data/
    ├── crew.db             # SQLite database
    └── brand_profile.json  # Brand voice config
```

## Dashboard

The dashboard at `http://127.0.0.1:8000` provides:
- System overview with stats
- Bot health monitoring
- Job tracking with full pipeline history
- Quality score details per video
- Content variation viewer
- Analytics and insights
- Report generation
- Chief's command interface

### Chief Commands

Type commands in the sidebar command box:

```
status          — System overview
bots            — All bot statuses
health          — Full health check
jobs            — List active jobs
process <id>    — Run a job through the pipeline
approve <id>    — Approve for publishing
reject <id>     — Reject and re-queue
retry <id>      — Retry a failed job
report daily    — Generate daily report
analytics daily — Run analytics check
help            — Show all commands
```

## GPU Memory Management

Only one model loads at a time to fit in 6GB VRAM:

| Step | Model | VRAM |
|------|-------|------|
| FFmpeg encode | GPU encoder | ~0.5GB |
| faster-whisper | Whisper base | ~2GB |
| Llama 3.1 8B | Ollama | ~5GB |
| LLaVA | Ollama | ~5GB |
| API uploads | None | 0GB |

## Configuration

Edit `data/brand_profile.json` to set your channel's voice:

```json
{
    "tone": "casual, slightly humorous, relatable",
    "target_audience": "18-30",
    "hook_patterns": ["question", "bold claim", "controversy"],
    "banned_words": ["amazing", "unbelievable"],
    "posting_frequency": "1-2 per day"
}
```

## Stack

All free, all local:
- **Python 3.11+** — core language
- **FFmpeg** — video processing
- **faster-whisper** — speech-to-text with GPU acceleration
- **Ollama + Llama 3.1 8B** — AI brain for review, writing, strategy
- **Ollama + LLaVA** — vision model for frame analysis
- **SQLite** — job queue, analytics, logs
- **FastAPI** — dashboard server
- **YouTube Data API v3** — upload + analytics
- **Facebook Graph API** — page posting
