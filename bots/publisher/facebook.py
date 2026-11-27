"""
Facebook Graph API — Upload Reels + pull page insights.
Uses Page Access Token for publishing.
"""

from __future__ import annotations

import time
from pathlib import Path

import requests

from core.config import settings
from core.logger import get_logger

log = get_logger("dash")


def _api_url(endpoint: str) -> str:
    """Build Facebook Graph API URL."""
    return f"{settings.facebook.base_url}/{settings.facebook.api_version}/{endpoint}"


def _headers() -> dict:
    return {"Authorization": f"Bearer {settings.facebook.access_token}"}


def upload_reel(
    video_path: str,
    caption: str,
    hashtags: str = "",
) -> dict:
    """
    Upload a Reel to a Facebook Page.
    
    Facebook Reels upload is a 3-step process:
      1. Initialize upload session
      2. Upload video binary
      3. Publish the reel
    
    Returns:
        {"video_id": str, "url": str, "status": str}
    """
    page_id = settings.facebook.page_id
    if not page_id or not settings.facebook.access_token:
        raise RuntimeError(
            "Facebook credentials not configured. "
            "Set FACEBOOK_PAGE_ID and FACEBOOK_ACCESS_TOKEN in .env"
        )

    full_caption = caption
    if hashtags:
        full_caption = f"{caption}\n\n{hashtags}"

    # Step 1: Initialize upload
    log.info("Initializing Facebook Reel upload")
    init_response = requests.post(
        _api_url(f"{page_id}/video_reels"),
        headers=_headers(),
        json={
            "upload_phase": "start",
        },
        timeout=30,
    )
    init_response.raise_for_status()
    init_data = init_response.json()
    video_id = init_data["video_id"]
    upload_url = init_data.get("upload_url", "")

    log.info("Upload session created, video_id: %s", video_id)

    # Step 2: Upload video binary
    file_size = Path(video_path).stat().st_size
    log.info("Uploading video binary (%d bytes)", file_size)

    with open(video_path, "rb") as f:
        upload_response = requests.post(
            upload_url or _api_url(f"{video_id}"),
            headers={
                "Authorization": f"OAuth {settings.facebook.access_token}",
                "offset": "0",
                "file_size": str(file_size),
            },
            data=f,
            timeout=300,
        )
    upload_response.raise_for_status()
    log.info("Video binary uploaded")

    # Step 3: Publish the reel
    log.info("Publishing reel")
    publish_response = requests.post(
        _api_url(f"{page_id}/video_reels"),
        headers=_headers(),
        json={
            "upload_phase": "finish",
            "video_id": video_id,
            "title": full_caption[:100],
            "description": full_caption,
        },
        timeout=60,
    )
    publish_response.raise_for_status()
    publish_data = publish_response.json()

    final_id = publish_data.get("video_id", video_id)
    url = f"https://www.facebook.com/reel/{final_id}"
    log.info("Facebook Reel published: %s", url)

    return {
        "video_id": final_id,
        "url": url,
        "status": "published",
        "platform": "facebook_reels",
    }


def get_reel_insights(video_id: str) -> dict:
    """
    Pull insights for a specific Facebook Reel.
    Returns views, likes, comments, shares, etc.
    """
    try:
        response = requests.get(
            _api_url(f"{video_id}"),
            headers=_headers(),
            params={
                "fields": "views,likes.summary(true),comments.summary(true),shares,insights"
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()

        likes_count = 0
        if "likes" in data and "summary" in data["likes"]:
            likes_count = data["likes"]["summary"].get("total_count", 0)

        comments_count = 0
        if "comments" in data and "summary" in data["comments"]:
            comments_count = data["comments"]["summary"].get("total_count", 0)

        shares_count = 0
        if "shares" in data:
            shares_count = data["shares"].get("count", 0)

        return {
            "views": data.get("views", 0),
            "likes": likes_count,
            "comments": comments_count,
            "shares": shares_count,
        }

    except Exception as e:
        log.warning("Failed to pull Facebook insights for %s: %s", video_id, e)
        return {"views": 0, "likes": 0, "comments": 0, "shares": 0}


def get_page_stats() -> dict:
    """Get basic page statistics."""
    page_id = settings.facebook.page_id
    if not page_id:
        return {}

    try:
        response = requests.get(
            _api_url(page_id),
            headers=_headers(),
            params={"fields": "name,fan_count,followers_count"},
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
        return {
            "page_name": data.get("name", ""),
            "fans": data.get("fan_count", 0),
            "followers": data.get("followers_count", 0),
        }
    except Exception as e:
        log.warning("Failed to get page stats: %s", e)
        return {}
