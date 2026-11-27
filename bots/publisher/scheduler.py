"""
Optimal posting time scheduler.
Uses Bot 5 analytics data to determine best times to post.
Falls back to general best-practice defaults.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from core.database import db
from core.logger import get_logger

log = get_logger("dash")

# Default optimal posting windows (UTC offsets — adjust per timezone)
DEFAULT_SCHEDULE = {
    "youtube_shorts": {
        "best_hours": [12, 15, 18, 20],  # Noon, 3pm, 6pm, 8pm
        "best_days": [1, 2, 3, 4, 5],    # Mon-Fri
        "avoid_hours": [0, 1, 2, 3, 4, 5],  # Late night/early morning
    },
    "facebook_reels": {
        "best_hours": [9, 12, 15, 19],
        "best_days": [1, 2, 3, 4, 5],
        "avoid_hours": [0, 1, 2, 3, 4, 5],
    },
}


def get_optimal_post_time(platform: str) -> datetime:
    """
    Calculate the next optimal posting time for a platform.
    
    Strategy:
    1. Check Bot 5 insights for data-driven best times
    2. Fall back to default schedule
    3. Never schedule in avoid_hours
    4. Find the next available slot
    """
    # Try to get data-driven schedule from analytics
    learned_hours = _get_learned_best_hours(platform)

    if learned_hours:
        best_hours = learned_hours
        log.info("Using data-driven posting times for %s: %s", platform, best_hours)
    else:
        schedule = DEFAULT_SCHEDULE.get(platform, DEFAULT_SCHEDULE["youtube_shorts"])
        best_hours = schedule["best_hours"]
        log.info("Using default posting times for %s: %s", platform, best_hours)

    return _next_available_slot(best_hours, platform)


def _get_learned_best_hours(platform: str) -> list[int] | None:
    """
    Query analytics to find hours with highest average performance.
    Returns list of best hours if enough data exists.
    """
    try:
        rows = db.conn.execute("""
            SELECT 
                CAST(strftime('%H', pr.published_at) AS INTEGER) as hour,
                AVG(ad.views) as avg_views,
                COUNT(*) as count
            FROM publish_records pr
            JOIN analytics_data ad ON pr.id = ad.publish_record_id
            WHERE pr.platform = ? AND pr.status = 'published'
            GROUP BY hour
            HAVING count >= 3
            ORDER BY avg_views DESC
            LIMIT 4
        """, (platform,)).fetchall()

        if len(rows) >= 2:
            return [row[0] for row in rows]
    except Exception as e:
        log.debug("Could not query learned hours: %s", e)

    return None


def _next_available_slot(best_hours: list[int], platform: str) -> datetime:
    """Find the next available posting slot from best hours."""
    now = datetime.now()
    schedule = DEFAULT_SCHEDULE.get(platform, DEFAULT_SCHEDULE["youtube_shorts"])
    avoid = set(schedule.get("avoid_hours", []))

    # Check today and next 7 days
    for day_offset in range(8):
        check_date = now + timedelta(days=day_offset)

        for hour in sorted(best_hours):
            candidate = check_date.replace(hour=hour, minute=0, second=0, microsecond=0)

            # Skip if in the past
            if candidate <= now:
                continue

            # Skip avoid hours
            if hour in avoid:
                continue

            # Check no other video scheduled within 2 hours
            if not _slot_available(candidate, platform):
                continue

            return candidate

    # Fallback: next hour that's not in avoid
    fallback = now + timedelta(hours=1)
    fallback = fallback.replace(minute=0, second=0, microsecond=0)
    while fallback.hour in avoid:
        fallback += timedelta(hours=1)
    return fallback


def _slot_available(dt: datetime, platform: str, min_gap_hours: int = 2) -> bool:
    """Check if a time slot is available (no other posts within gap)."""
    try:
        window_start = (dt - timedelta(hours=min_gap_hours)).isoformat()
        window_end = (dt + timedelta(hours=min_gap_hours)).isoformat()
        count = db.conn.execute("""
            SELECT COUNT(*) FROM publish_records
            WHERE platform = ? AND status = 'published'
            AND published_at BETWEEN ? AND ?
        """, (platform, window_start, window_end)).fetchone()[0]
        return count == 0
    except Exception:
        return True


def should_post_now(platform: str) -> bool:
    """Quick check: is now a good time to post?"""
    now = datetime.now()
    schedule = DEFAULT_SCHEDULE.get(platform, DEFAULT_SCHEDULE["youtube_shorts"])
    avoid = set(schedule.get("avoid_hours", []))
    best = set(schedule["best_hours"])

    if now.hour in avoid:
        return False
    if now.hour in best:
        return True
    return True  # Acceptable but not optimal
