"""
Report generation for Bot 6 (Chief).
Produces daily, weekly, and monthly performance reports.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from core.database import db
from core.logger import get_logger

log = get_logger("chief")


def daily_report() -> dict:
    """
    Daily report:
    - Jobs processed today
    - Quality scores
    - Publish status
    - Bot health
    """
    today = datetime.now().date().isoformat()
    tomorrow = (datetime.now().date() + timedelta(days=1)).isoformat()

    # Jobs created today
    jobs_created = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE DATE(created_at) = ?", (today,)
    ).fetchone()[0]

    jobs_completed = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE DATE(completed_at) = ? AND status = ?",
        (today, "completed"),
    ).fetchone()[0]

    jobs_failed = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE DATE(updated_at) = ? AND status IN (?, ?)",
        (today, "failed", "dead_letter"),
    ).fetchone()[0]

    # Quality scores today
    quality = db.conn.execute("""
        SELECT AVG(overall_score), MIN(overall_score), MAX(overall_score),
               SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) as pass_count,
               COUNT(*) as total_reviews
        FROM quality_scores WHERE DATE(created_at) = ?
    """, (today,)).fetchone()

    # Published today
    published = db.conn.execute("""
        SELECT platform, COUNT(*) as count
        FROM publish_records
        WHERE DATE(published_at) = ? AND status = 'published'
        GROUP BY platform
    """, (today,)).fetchall()

    # Pipeline timing
    avg_time = db.conn.execute("""
        SELECT AVG(duration_sec) FROM pipeline_timing
        WHERE DATE(started_at) = ? AND duration_sec IS NOT NULL
    """, (today,)).fetchone()[0]

    report_data = {
        "date": today,
        "type": "daily",
        "jobs": {
            "created": jobs_created,
            "completed": jobs_completed,
            "failed": jobs_failed,
        },
        "quality": {
            "avg_score": round(quality[0], 1) if quality[0] else 0,
            "min_score": quality[1] or 0,
            "max_score": quality[2] or 0,
            "pass_rate": f"{quality[3] / quality[4] * 100:.0f}%" if quality[4] else "N/A",
            "total_reviews": quality[4] or 0,
        },
        "published": {dict(r)["platform"]: dict(r)["count"] for r in published},
        "avg_pipeline_time_sec": round(avg_time, 1) if avg_time else 0,
        "bots": db.get_all_bot_status(),
    }

    summary = (
        f"Daily: {jobs_completed} completed, {jobs_failed} failed, "
        f"avg quality {report_data['quality']['avg_score']}/10"
    )
    db.save_report("daily", summary, report_data, today, today)

    log.info("Daily report generated: %s", summary)
    return report_data


def weekly_report() -> dict:
    """Weekly aggregated report."""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=7)

    total_jobs = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE DATE(created_at) BETWEEN ? AND ?",
        (start_date.isoformat(), end_date.isoformat()),
    ).fetchone()[0]

    completed = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE DATE(completed_at) BETWEEN ? AND ? AND status = ?",
        (start_date.isoformat(), end_date.isoformat(), "completed"),
    ).fetchone()[0]

    avg_quality = db.conn.execute("""
        SELECT AVG(overall_score) FROM quality_scores
        WHERE DATE(created_at) BETWEEN ? AND ?
    """, (start_date.isoformat(), end_date.isoformat())).fetchone()[0]

    # Analytics performance
    analytics = db.conn.execute("""
        SELECT SUM(views), SUM(likes), SUM(comments), AVG(views)
        FROM analytics_data
        WHERE DATE(snapshot_at) BETWEEN ? AND ?
    """, (start_date.isoformat(), end_date.isoformat())).fetchone()

    report_data = {
        "period": f"{start_date} to {end_date}",
        "type": "weekly",
        "jobs": {"total": total_jobs, "completed": completed},
        "avg_quality": round(avg_quality, 1) if avg_quality else 0,
        "analytics": {
            "total_views": analytics[0] or 0,
            "total_likes": analytics[1] or 0,
            "total_comments": analytics[2] or 0,
            "avg_views_per_video": round(analytics[3]) if analytics[3] else 0,
        },
    }

    summary = f"Weekly: {completed}/{total_jobs} jobs, {report_data['analytics']['total_views']} views"
    db.save_report("weekly", summary, report_data,
                   start_date.isoformat(), end_date.isoformat())

    log.info("Weekly report generated: %s", summary)
    return report_data


def monthly_report() -> dict:
    """Monthly comprehensive report."""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=30)

    total = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE DATE(created_at) BETWEEN ? AND ?",
        (start_date.isoformat(), end_date.isoformat()),
    ).fetchone()[0]

    completed = db.conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE status = ? AND DATE(completed_at) BETWEEN ? AND ?",
        ("completed", start_date.isoformat(), end_date.isoformat()),
    ).fetchone()[0]

    analytics = db.conn.execute("""
        SELECT pr.platform, SUM(ad.views), SUM(ad.likes),
               AVG(ad.views), AVG(ad.avg_view_duration)
        FROM analytics_data ad
        JOIN publish_records pr ON ad.publish_record_id = pr.id
        WHERE DATE(ad.snapshot_at) BETWEEN ? AND ?
        GROUP BY pr.platform
    """, (start_date.isoformat(), end_date.isoformat())).fetchall()

    platform_data = {}
    for row in analytics:
        d = dict(row)
        platform_data[d["platform"]] = d

    report_data = {
        "period": f"{start_date} to {end_date}",
        "type": "monthly",
        "total_jobs": total,
        "completed_jobs": completed,
        "completion_rate": f"{completed / total * 100:.0f}%" if total else "N/A",
        "platform_analytics": platform_data,
        "bots": db.get_all_bot_status(),
    }

    summary = f"Monthly: {completed}/{total} jobs, {len(platform_data)} platforms"
    db.save_report("monthly", summary, report_data,
                   start_date.isoformat(), end_date.isoformat())

    log.info("Monthly report generated: %s", summary)
    return report_data
