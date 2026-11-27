"""
YouTube Data API v3 — Upload Shorts + pull analytics.
Uses OAuth 2.0 for authenticated uploads.
"""

from __future__ import annotations

import os
import json
from pathlib import Path
from typing import Any

from core.config import settings
from core.logger import get_logger

log = get_logger("dash")


def get_youtube_service(api_name: str = "youtube", api_version: str = "v3"):
    """
    Build an authenticated YouTube API service.
    Uses stored OAuth tokens, initiates flow if needed.
    """
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    token_path = Path(settings.project_root) / settings.youtube.token_file
    creds = None

    if token_path.exists():
        creds = Credentials.from_authorized_user_file(
            str(token_path), settings.youtube.scopes
        )

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not settings.youtube.client_id:
                raise RuntimeError(
                    "YouTube credentials not configured. "
                    "Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET in .env"
                )
            # Build client config from env vars
            client_config = {
                "installed": {
                    "client_id": settings.youtube.client_id,
                    "client_secret": settings.youtube.client_secret,
                    "redirect_uris": ["http://localhost"],
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
            flow = InstalledAppFlow.from_client_config(
                client_config, settings.youtube.scopes
            )
            creds = flow.run_local_server(port=0)

        # Save tokens for next time
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(creds.to_json(), encoding="utf-8")
        log.info("YouTube OAuth tokens saved to %s", token_path)

    return build(api_name, api_version, credentials=creds)


def upload_short(
    video_path: str,
    title: str,
    description: str,
    tags: list[str] | None = None,
    privacy: str = "public",
) -> dict:
    """
    Upload a video as a YouTube Short.
    
    Returns:
        {"video_id": str, "url": str, "status": str}
    """
    from googleapiclient.http import MediaFileUpload

    service = get_youtube_service()

    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags or [],
            "categoryId": "22",  # People & Blogs
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "shorts": {"shortsComplianceStatus": "COMPLIANT"},
        },
    }

    media = MediaFileUpload(
        video_path,
        mimetype="video/mp4",
        resumable=True,
        chunksize=10 * 1024 * 1024,  # 10MB chunks
    )

    log.info("Uploading to YouTube: %s", title)
    request = service.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log.info("Upload progress: %d%%", int(status.progress() * 100))

    video_id = response["id"]
    url = f"https://youtube.com/shorts/{video_id}"
    log.info("YouTube upload complete: %s", url)

    return {
        "video_id": video_id,
        "url": url,
        "status": "published",
        "platform": "youtube_shorts",
    }


def get_video_analytics(video_id: str) -> dict:
    """
    Pull analytics for a specific video using YouTube Analytics API.
    Returns views, likes, comments, watch time, etc.
    """
    try:
        service = get_youtube_service("youtubeAnalytics", "v2")

        response = service.reports().query(
            ids="channel==MINE",
            startDate="2020-01-01",
            endDate="2099-12-31",
            metrics="views,likes,comments,shares,averageViewDuration,estimatedMinutesWatched",
            filters=f"video=={video_id}",
        ).execute()

        if response.get("rows") and len(response["rows"]) > 0:
            row = response["rows"][0]
            headers = [h["name"] for h in response["columnHeaders"]]
            data = dict(zip(headers, row))

            return {
                "views": data.get("views", 0),
                "likes": data.get("likes", 0),
                "comments": data.get("comments", 0),
                "shares": data.get("shares", 0),
                "avg_view_duration": data.get("averageViewDuration", 0),
                "watch_time_seconds": data.get("estimatedMinutesWatched", 0) * 60,
            }

    except Exception as e:
        log.warning("Failed to pull YouTube analytics for %s: %s", video_id, e)

    return {"views": 0, "likes": 0, "comments": 0, "shares": 0}


def get_channel_stats() -> dict:
    """Get basic channel statistics."""
    try:
        service = get_youtube_service()
        response = service.channels().list(
            part="statistics,snippet",
            mine=True,
        ).execute()

        if response.get("items"):
            stats = response["items"][0]["statistics"]
            snippet = response["items"][0]["snippet"]
            return {
                "channel_name": snippet.get("title", ""),
                "subscribers": int(stats.get("subscriberCount", 0)),
                "total_views": int(stats.get("viewCount", 0)),
                "total_videos": int(stats.get("videoCount", 0)),
            }
    except Exception as e:
        log.warning("Failed to get channel stats: %s", e)

    return {}
