"""
Platform-specific metadata rules for content generation.
Each platform has different limits, best practices, and formatting.
"""

from __future__ import annotations

PLATFORM_RULES = {
    "youtube_shorts": {
        "display_name": "YouTube Shorts",
        "title_max_chars": 100,
        "description_max_chars": 5000,
        "hashtag_max": 15,
        "hashtag_in_description": True,
        "supports_caption": False,  # Shorts don't have a separate caption field
        "tips": [
            "Title should be curiosity-driven or bold",
            "Front-load keywords in title",
            "Use #Shorts hashtag",
            "Description should include searchable keywords",
            "First 2 lines of description show before 'Show more'",
        ],
        "required_hashtags": ["#Shorts"],
    },
    "facebook_reels": {
        "display_name": "Facebook Reels",
        "title_max_chars": 0,  # Reels don't have titles
        "description_max_chars": 2200,
        "hashtag_max": 30,
        "hashtag_in_description": True,
        "supports_caption": True,
        "tips": [
            "Caption is the main text — make it engaging",
            "First line is the hook (shows before 'See more')",
            "Mix broad and niche hashtags",
            "Emojis can boost engagement but don't overdo it",
            "Call-to-action in caption works well",
        ],
        "required_hashtags": [],
    },
    "tiktok": {
        "display_name": "TikTok",
        "title_max_chars": 0,
        "description_max_chars": 2200,
        "hashtag_max": 10,
        "hashtag_in_description": True,
        "supports_caption": True,
        "tips": [
            "Caption doubles as description",
            "Use trending hashtags mixed with niche ones",
            "Keep it short — most engagement comes from the video itself",
            "Trending sounds referenced in caption can boost reach",
        ],
        "required_hashtags": [],
    },
}


def get_rules(platform: str) -> dict:
    """Get rules for a specific platform."""
    return PLATFORM_RULES.get(platform, PLATFORM_RULES["youtube_shorts"])


def get_active_platforms() -> list[str]:
    """Get all configured platforms."""
    from core.brand_profile import brand
    return brand.platforms


def format_for_platform(platform: str, title: str, caption: str,
                        description: str, hashtags: list[str]) -> dict:
    """
    Format content to fit platform constraints.
    Truncates fields that exceed limits.
    """
    rules = get_rules(platform)

    # Truncate title
    if rules["title_max_chars"] > 0 and len(title) > rules["title_max_chars"]:
        title = title[: rules["title_max_chars"] - 3] + "..."

    # Truncate description
    max_desc = rules["description_max_chars"]
    if max_desc > 0 and len(description) > max_desc:
        description = description[: max_desc - 3] + "..."

    # Limit hashtags
    max_tags = rules["hashtag_max"]
    required = rules.get("required_hashtags", [])
    # Ensure required hashtags are included
    final_tags = list(required)
    for tag in hashtags:
        if tag not in final_tags and len(final_tags) < max_tags:
            final_tags.append(tag)

    return {
        "platform": platform,
        "title": title,
        "caption": caption,
        "description": description,
        "hashtags": final_tags,
        "hashtag_string": " ".join(final_tags),
    }
