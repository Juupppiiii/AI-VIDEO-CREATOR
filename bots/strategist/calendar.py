"""
Content calendar — planning, deduplication, and series tracking.
Prevents repetitive content and maintains a publishing rhythm.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from core.database import db
from core.logger import get_logger

log = get_logger("nova")


def get_calendar(days_ahead: int = 14) -> list[dict]:
    """Get content calendar for the next N days."""
    start = datetime.now().isoformat()
    end = (datetime.now() + timedelta(days=days_ahead)).isoformat()

    rows = db.conn.execute("""
        SELECT cc.*, j.source_file, j.status as job_status
        FROM content_calendar cc
        LEFT JOIN jobs j ON cc.job_id = j.id
        WHERE cc.planned_date BETWEEN ? AND ?
        ORDER BY cc.planned_date ASC
    """, (start, end)).fetchall()

    return [dict(r) for r in rows]


def add_to_calendar(
    planned_date: str,
    topic: str,
    content_type: str = "short",
    platform: str = "",
    notes: str = "",
) -> int:
    """Add a planned content item to the calendar."""
    # Check for duplicates
    if _is_duplicate(topic, planned_date):
        log.warning("Duplicate topic detected: %s — skipping", topic)
        return -1

    cur = db.conn.execute(
        """INSERT INTO content_calendar 
           (planned_date, topic, content_type, platform, notes, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (planned_date, topic, content_type, platform, notes, datetime.now().isoformat()),
    )
    db.conn.commit()
    log.info("Calendar: added '%s' for %s", topic, planned_date)
    return cur.lastrowid


def link_job_to_calendar(calendar_id: int, job_id: int):
    """Link a pipeline job to a calendar entry."""
    db.conn.execute(
        "UPDATE content_calendar SET status = 'in_progress', job_id = ? WHERE id = ?",
        (job_id, calendar_id),
    )
    db.conn.commit()


def mark_published(calendar_id: int):
    """Mark a calendar entry as published."""
    db.conn.execute(
        "UPDATE content_calendar SET status = 'published' WHERE id = ?",
        (calendar_id,),
    )
    db.conn.commit()


def _is_duplicate(topic: str, planned_date: str, similarity_days: int = 7) -> bool:
    """
    Check if a similar topic was recently planned.
    Simple keyword overlap check.
    """
    window_start = (
        datetime.fromisoformat(planned_date) - timedelta(days=similarity_days)
    ).isoformat()
    window_end = (
        datetime.fromisoformat(planned_date) + timedelta(days=similarity_days)
    ).isoformat()

    rows = db.conn.execute("""
        SELECT topic FROM content_calendar
        WHERE planned_date BETWEEN ? AND ?
        AND status != 'cancelled'
    """, (window_start, window_end)).fetchall()

    topic_words = set(topic.lower().split())
    for row in rows:
        existing_words = set(row[0].lower().split())
        overlap = len(topic_words & existing_words)
        if overlap >= len(topic_words) * 0.6:  # 60% word overlap = duplicate
            return True

    return False


def get_publishing_gaps(days: int = 7) -> list[str]:
    """
    Find days in the next N days with no planned or published content.
    Returns list of gap dates.
    """
    gaps = []
    today = datetime.now().date()

    for i in range(days):
        check_date = today + timedelta(days=i)
        date_str = check_date.isoformat()

        count = db.conn.execute("""
            SELECT COUNT(*) FROM content_calendar
            WHERE DATE(planned_date) = ?
            AND status NOT IN ('cancelled')
        """, (date_str,)).fetchone()[0]

        published = db.conn.execute("""
            SELECT COUNT(*) FROM publish_records
            WHERE DATE(published_at) = ?
            AND status = 'published'
        """, (date_str,)).fetchone()[0]

        if count == 0 and published == 0:
            gaps.append(date_str)

    return gaps


def suggest_topics(count: int = 5) -> list[dict]:
    """
    Suggest content topics based on performance data and gaps.
    Avoids recent topics and prioritizes high-performing themes.
    """
    # Get recent high-performing topics
    top_rows = db.conn.execute("""
        SELECT cm.title, cm.caption, AVG(ad.views) as avg_views
        FROM content_metadata cm
        JOIN publish_records pr ON cm.job_id = pr.job_id
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE cm.is_selected = 1
        GROUP BY cm.id
        ORDER BY avg_views DESC
        LIMIT 20
    """).fetchall()

    # Get recent topics to avoid
    recent = db.conn.execute("""
        SELECT topic FROM content_calendar
        WHERE planned_date >= datetime('now', '-14 days')
    """).fetchall()
    recent_topics = {r[0].lower() for r in recent}

    suggestions = []
    for row in top_rows:
        topic = dict(row).get("title", "")
        if topic.lower() not in recent_topics:
            suggestions.append({
                "topic": topic,
                "reason": f"Similar content averaged {int(dict(row)['avg_views'])} views",
                "source": "performance_data",
            })
        if len(suggestions) >= count:
            break

    return suggestions
