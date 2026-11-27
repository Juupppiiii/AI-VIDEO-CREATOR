"""
Brand profile loader — shared tone, audience, and style rules
that all bots follow for consistent content output.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from core.config import settings
from core.logger import get_logger

log = get_logger("brand")

DEFAULT_PROFILE = {
    "name": "My Channel",
    "tone": "casual, slightly humorous, relatable",
    "target_audience": "18-30",
    "niche": "",
    "banned_words": [],
    "caption_style": "short, punchy, emoji-light",
    "hashtag_rules": {"max_count": 5, "strategy": "mix of broad + niche",
                      "always_include": [], "never_include": []},
    "hook_patterns": ["question", "bold claim", "controversy", "story opener"],
    "posting_frequency": "1-2 per day",
    "platforms": ["youtube_shorts", "facebook_reels"],
    "visual_style": {
        "subtitle_font": "Montserrat-Bold",
        "subtitle_color": "#FFFFFF",
        "subtitle_outline": "#000000",
        "subtitle_position": "center",
        "intro_duration_sec": 1.5,
        "outro_duration_sec": 2.0,
    },
    "content_rules": {
        "min_video_duration_sec": 15,
        "max_video_duration_sec": 60,
        "target_duration_sec": 30,
        "audio_normalize_target_db": -16,
        "background_music_volume": 0.15,
    },
}


class BrandProfile:
    """
    Loads and provides access to the brand profile.
    All bots read from this for consistent voice and style.
    """

    def __init__(self, profile_path: Path | None = None):
        self._path = profile_path or (settings.pipeline.data_dir / "brand_profile.json")
        self._data: dict = {}
        self.load()

    def load(self):
        """Load profile from JSON file, falling back to defaults."""
        if self._path.exists():
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
                log.info("Brand profile loaded from %s", self._path)
            except (json.JSONDecodeError, OSError) as e:
                log.warning("Failed to load brand profile: %s — using defaults", e)
                self._data = DEFAULT_PROFILE.copy()
        else:
            log.info("No brand profile found — creating default at %s", self._path)
            self._data = DEFAULT_PROFILE.copy()
            self.save()

    def save(self):
        """Save current profile to disk."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=4, ensure_ascii=False)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    @property
    def name(self) -> str:
        return self._data.get("name", "")

    @property
    def tone(self) -> str:
        return self._data.get("tone", "")

    @property
    def target_audience(self) -> str:
        return self._data.get("target_audience", "")

    @property
    def niche(self) -> str:
        return self._data.get("niche", "")

    @property
    def banned_words(self) -> list[str]:
        return self._data.get("banned_words", [])

    @property
    def caption_style(self) -> str:
        return self._data.get("caption_style", "")

    @property
    def hashtag_rules(self) -> dict:
        return self._data.get("hashtag_rules", {})

    @property
    def hook_patterns(self) -> list[str]:
        return self._data.get("hook_patterns", [])

    @property
    def platforms(self) -> list[str]:
        return self._data.get("platforms", [])

    @property
    def visual_style(self) -> dict:
        return self._data.get("visual_style", {})

    @property
    def content_rules(self) -> dict:
        return self._data.get("content_rules", {})

    def to_prompt_context(self) -> str:
        """
        Format brand profile as a text block to inject into AI prompts.
        Used by Bots 1-5 for consistent output.
        """
        return f"""=== BRAND PROFILE ===
Channel: {self.name}
Tone: {self.tone}
Target Audience: {self.target_audience}
Niche: {self.niche}
Caption Style: {self.caption_style}
Banned Words: {', '.join(self.banned_words) if self.banned_words else 'none'}
Hook Patterns: {', '.join(self.hook_patterns)}
Hashtag Rules: max {self.hashtag_rules.get('max_count', 5)}, {self.hashtag_rules.get('strategy', '')}
Platforms: {', '.join(self.platforms)}
=== END BRAND PROFILE ==="""

    @property
    def raw(self) -> dict:
        """Raw profile dict for serialization."""
        return self._data.copy()


# Singleton
brand = BrandProfile()
