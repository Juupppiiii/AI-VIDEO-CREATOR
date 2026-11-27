"""
Analytics puller — fetches performance data from YouTube + Facebook.
Runs after videos have been live for 48+ hours.
"""

from __future__ import annotations

from core.database import db
from core.logger import get_logger

log = get_logger("nova")


def pull_all_pending_analytics(min_hours: int = 48) -> list[dict]:
    """
    Pull analytics for all published videos that are old enough.
    Returns list of analytics results.
    """
    records = db.get_published_without_analytics(hours_old=min_hours)
    results = []

    for record in records:
        platform = record["platform"]
        video_id = record["platform_video_id"]
        record_id = record["id"]

        if not video_id:
            log.warning("No platform video ID for record #%d", record_id)
            continue

        log.info("Pulling analytics for %s video %s", platform, video_id)

        try:
            if platform == "youtube_shorts":
                data = _pull_youtube(video_id)
            elif platform == "facebook_reels":
                data = _pull_facebook(video_id)
            else:
                log.warning("Unknown platform for analytics: %s", platform)
                continue

            if data and data.get("views", 0) > 0:
                db.save_analytics(record_id, platform, data)
                results.append({
                    "record_id": record_id,
                    "platform": platform,
                    "video_id": video_id,
                    "data": data,
                })
                log.info("Analytics saved: %s — %d views", video_id, data.get("views", 0))
            else:
                log.info("No analytics data yet for %s", video_id)

        except Exception as e:
            log.warning("Failed to pull analytics for %s: %s", video_id, e)

    log.info("Analytics pull complete: %d records updated", len(results))
    return results


def _pull_youtube(video_id: str) -> dict:
    """Pull YouTube analytics for a video."""
    from bots.publisher.youtube import get_video_analytics
    return get_video_analytics(video_id)


def _pull_facebook(video_id: str) -> dict:
    """Pull Facebook insights for a reel."""
    from bots.publisher.facebook import get_reel_insights
    return get_reel_insights(video_id)


def get_performance_summary(days: int = 30) -> dict:
    """
    Aggregate performance metrics across all platforms for the last N days.
    """
    rows = db.conn.execute("""
        SELECT 
            pr.platform,
            COUNT(DISTINCT pr.job_id) as video_count,
            SUM(ad.views) as total_views,
            SUM(ad.likes) as total_likes,
            SUM(ad.comments) as total_comments,
            SUM(ad.shares) as total_shares,
            AVG(ad.views) as avg_views,
            AVG(ad.likes) as avg_likes,
            AVG(ad.avg_view_duration) as avg_duration,
            AVG(ad.retention_rate) as avg_retention
        FROM publish_records pr
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE pr.published_at >= datetime('now', ? || ' days')
        GROUP BY pr.platform
    """, (f"-{days}",)).fetchall()

    summary = {}
    for row in rows:
        data = dict(row)
        summary[data["platform"]] = data

    return summary


def get_top_videos(limit: int = 10) -> list[dict]:
    """Get top performing videos by views."""
    rows = db.conn.execute("""
        SELECT pr.platform, pr.platform_video_id, pr.publish_url,
               cm.title, cm.caption,
               ad.views, ad.likes, ad.comments, ad.shares,
               ad.avg_view_duration
        FROM analytics_data ad
        JOIN publish_records pr ON ad.publish_record_id = pr.id
        LEFT JOIN content_metadata cm ON pr.metadata_id = cm.id
        ORDER BY ad.views DESC
        LIMIT ?
    """, (limit,)).fetchall()

    return [dict(r) for r in rows]
