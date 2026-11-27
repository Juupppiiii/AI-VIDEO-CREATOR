"""
Centralized configuration for AI Content Crew.
Loads from .env file with sensible defaults for local development.
"""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings
from pydantic import Field

# Load .env from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class OllamaConfig(BaseSettings):
    """Ollama local AI server settings."""
    host: str = Field(default="http://localhost:11434", alias="OLLAMA_HOST")
    text_model: str = Field(default="llama3.1:8b", alias="OLLAMA_TEXT_MODEL")
    vision_model: str = Field(default="llava", alias="OLLAMA_VISION_MODEL")
    request_timeout: int = 300  # 5 min for large generations


class YouTubeConfig(BaseSettings):
    """YouTube Data API v3 settings."""
    client_id: str = Field(default="", alias="YOUTUBE_CLIENT_ID")
    client_secret: str = Field(default="", alias="YOUTUBE_CLIENT_SECRET")
    api_key: str = Field(default="", alias="YOUTUBE_API_KEY")
    token_file: str = "data/youtube_token.json"
    scopes: list[str] = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
    ]


class FacebookConfig(BaseSettings):
    """Facebook Graph API settings."""
    page_id: str = Field(default="", alias="FACEBOOK_PAGE_ID")
    access_token: str = Field(default="", alias="FACEBOOK_ACCESS_TOKEN")
    api_version: str = "v18.0"
    base_url: str = "https://graph.facebook.com"


class GeminiConfig(BaseSettings):
    """Google Gemini fallback (free tier: 15 RPM, 1M tokens/day)."""
    api_key: str = Field(default="", alias="GEMINI_API_KEY")
    model: str = "gemini-1.5-flash"
    enabled: bool = False  # Only used as fallback


class PipelineConfig(BaseSettings):
    """Pipeline directories and processing settings."""
    queue_dir: Path = Field(default=PROJECT_ROOT / "queue", alias="QUEUE_DIR")
    output_dir: Path = Field(default=PROJECT_ROOT / "output", alias="OUTPUT_DIR")
    approved_dir: Path = Field(default=PROJECT_ROOT / "approved", alias="APPROVED_DIR")
    data_dir: Path = Field(default=PROJECT_ROOT / "data", alias="DATA_DIR")
    templates_dir: Path = PROJECT_ROOT / "templates"
    db_path: Path = PROJECT_ROOT / "data" / "crew.db"

    min_quality_score: int = Field(default=7, alias="MIN_QUALITY_SCORE")
    max_retries: int = Field(default=3, alias="MAX_RETRIES")
    require_human_approval: bool = Field(default=True, alias="REQUIRE_HUMAN_APPROVAL")

    # Supported video formats
    video_extensions: list[str] = [".mp4", ".mov", ".avi", ".mkv", ".webm"]


class GPUConfig(BaseSettings):
    """GPU memory management for sequential model loading."""
    max_vram_gb: float = Field(default=6.0, alias="MAX_VRAM_GB")
    sequential_loading: bool = Field(default=True, alias="SEQUENTIAL_LOADING")


class DashboardConfig(BaseSettings):
    """FastAPI dashboard server settings."""
    host: str = Field(default="127.0.0.1", alias="DASHBOARD_HOST")
    port: int = Field(default=8000, alias="DASHBOARD_PORT")


class LogConfig(BaseSettings):
    """Logging configuration."""
    level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_dir: Path = Field(default=PROJECT_ROOT / "logs", alias="LOG_DIR")


class Settings:
    """Master settings container — single access point for all config."""

    def __init__(self):
        self.project_root = PROJECT_ROOT
        self.ollama = OllamaConfig()
        self.youtube = YouTubeConfig()
        self.facebook = FacebookConfig()
        self.gemini = GeminiConfig()
        self.pipeline = PipelineConfig()
        self.gpu = GPUConfig()
        self.dashboard = DashboardConfig()
        self.log = LogConfig()
        self._ensure_directories()

    def _ensure_directories(self):
        """Create required directories if they don't exist."""
        dirs = [
            self.pipeline.queue_dir,
            self.pipeline.output_dir,
            self.pipeline.approved_dir,
            self.pipeline.data_dir,
            self.pipeline.templates_dir,
            self.log.log_dir,
            self.pipeline.data_dir / "analytics",
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)


# Singleton instance
settings = Settings()
