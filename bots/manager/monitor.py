"""
System monitoring — tracks all bot status, detects stuck jobs,
and produces health reports.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from core.database import db, JobStatus
from core.logger import get_logger

log = get_logger("chief")

STUCK_THRESHOLD_MINUTES = 30  # Job is "stuck" if no update in 30 min


def check_all_bots() -> list[dict]:
    """Get status of all bots with health indicators."""
    bots = db.get_all_bot_status()
    results = []

    for bot in bots:
        health = "healthy"
        notes = []

        # Check if bot has been "working" too long
        if bot["state"] == "working" and bot["last_active"]:
            try:
                last = datetime.fromisoformat(bot["last_active"])
                if datetime.now() - last > timedelta(minutes=STUCK_THRESHOLD_MINUTES):
                    health = "stuck"
                    notes.append(f"Working for {(datetime.now() - last).total_seconds() / 60:.0f}m")
            except (ValueError, TypeError):
                pass

        # Check error rate
        total = bot["total_jobs_processed"] + bot["total_errors"]
        if total > 5:
            error_rate = bot["total_errors"] / total
            if error_rate > 0.3:
                health = "degraded"
                notes.append(f"Error rate: {error_rate:.0%}")

        if bot["state"] == "failed":
            health = "failed"

        results.append({
            "name": bot["bot_name"],
            "display_name": bot["display_name"],
            "state": bot["state"],
            "health": health,
            "current_job": bot["current_job_id"],
            "total_processed": bot["total_jobs_processed"],
            "total_errors": bot["total_errors"],
            "avg_time_sec": round(bot["avg_processing_time_sec"], 1),
            "last_active": bot["last_active"],
            "notes": notes,
        })

    return results


def detect_stuck_jobs() -> list[dict]:
    """Find jobs that haven't been updated recently."""
    threshold = (datetime.now() - timedelta(minutes=STUCK_THRESHOLD_MINUTES)).isoformat()

    rows = db.conn.execute("""
        SELECT * FROM jobs
        WHERE status NOT IN (?, ?, ?)
        AND updated_at < ?
    """, (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD_LETTER, threshold)).fetchall()

    stuck = []
    for row in rows:
        job = dict(row)
        stuck.append({
            "job_id": job["id"],
            "status": job["status"],
            "current_bot": job["current_bot"],
            "last_update": job["updated_at"],
            "source_file": job["source_file"],
        })

    if stuck:
        log.warning("Found %d stuck jobs", len(stuck))

    return stuck


def health_report() -> dict:
    """Generate overall system health report."""
    bots = check_all_bots()
    stuck = detect_stuck_jobs()

    # Overall status
    bot_states = [b["health"] for b in bots]
    if "failed" in bot_states:
        overall = "critical"
    elif "stuck" in bot_states or "degraded" in bot_states:
        overall = "degraded"
    elif stuck:
        overall = "warning"
    else:
        overall = "healthy"

    summary = db.get_dashboard_summary()

    return {
        "overall_status": overall,
        "timestamp": datetime.now().isoformat(),
        "bots": bots,
        "stuck_jobs": stuck,
        "pipeline_summary": summary,
    }
