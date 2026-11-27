"""
Chief's command interface — parse and execute user commands.
Used by dashboard and CLI to interact with the system.
"""

from __future__ import annotations

from core.database import db, JobStatus
from core.logger import get_logger

log = get_logger("chief")


def execute_command(command: str, manager) -> str:
    """
    Parse and execute a command string.
    Returns a human-readable response.
    """
    parts = command.strip().lower().split()
    if not parts:
        return "No command provided. Type 'help' for available commands."

    cmd = parts[0]
    args = parts[1:]

    try:
        if cmd == "help":
            return _help()
        elif cmd == "status":
            return _status()
        elif cmd == "jobs":
            return _jobs(args)
        elif cmd == "process":
            return _process(args, manager)
        elif cmd == "approve":
            return _approve(args, manager)
        elif cmd == "reject":
            return _reject(args)
        elif cmd == "report":
            return _report(args, manager)
        elif cmd == "health":
            return _health(manager)
        elif cmd == "retry":
            return _retry(args, manager)
        elif cmd == "analytics":
            return _run_analytics(args, manager)
        elif cmd == "bots":
            return _bots()
        else:
            return f"Unknown command: '{cmd}'. Type 'help' for available commands."
    except Exception as e:
        log.error("Command '%s' failed: %s", command, e)
        return f"Error: {e}"


def _help() -> str:
    return """
📋 AI Content Crew — Chief's Commands
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  status          — System overview
  bots            — All bot statuses
  health          — Full health check
  jobs            — List active jobs
  jobs all        — List all jobs
  jobs queued     — List queued jobs
  process <id>    — Process a specific job through the pipeline
  approve <id>    — Approve a job for publishing
  reject <id>     — Reject a job back to queue
  retry <id>      — Retry a failed job
  report daily    — Generate daily report
  report weekly   — Generate weekly report
  report monthly  — Generate monthly report
  analytics daily — Run daily analytics check
  analytics weekly— Run weekly analysis
  help            — Show this help
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"""


def _status() -> str:
    summary = db.get_dashboard_summary()
    lines = [
        "📊 System Status",
        f"  Total jobs:    {summary['jobs_total']}",
        f"  Active:        {summary['jobs_active']}",
        f"  Completed:     {summary['jobs_completed']}",
        f"  Failed:        {summary['jobs_failed']}",
        f"  Avg Quality:   {summary['avg_quality_score']}/10",
        "",
        "🤖 Bots:",
    ]
    for bot in summary["bots"]:
        icon = {"idle": "🟢", "working": "🔵", "failed": "🔴", "stuck": "🟡"}.get(
            bot["state"], "⚪"
        )
        lines.append(f"  {icon} {bot['display_name']}: {bot['state']}")
    return "\n".join(lines)


def _jobs(args: list[str]) -> str:
    if args and args[0] == "all":
        rows = db.conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 20").fetchall()
    elif args and args[0] in [s.value for s in JobStatus]:
        rows = db.conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY created_at DESC",
            (args[0],),
        ).fetchall()
    else:
        rows = db.conn.execute(
            "SELECT * FROM jobs WHERE status NOT IN (?, ?, ?) ORDER BY created_at ASC",
            (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD_LETTER),
        ).fetchall()

    if not rows:
        return "No jobs found."

    lines = ["📁 Jobs:"]
    for r in rows:
        job = dict(r)
        lines.append(
            f"  #{job['id']} | {job['status']:<20} | {job['source_file']}"
            f" | retries: {job['retry_count']}"
        )
    return "\n".join(lines)


def _process(args: list[str], manager) -> str:
    if not args:
        return "Usage: process <job_id>"
    job_id = int(args[0])
    job = db.get_job(job_id)
    if not job:
        return f"Job #{job_id} not found."
    result = manager.process_job(job_id)
    return f"Job #{job_id} processed — status: {result.get('final_status', 'unknown')}"


def _approve(args: list[str], manager) -> str:
    if not args:
        return "Usage: approve <job_id>"
    job_id = int(args[0])
    result = manager.publish_approved_job(job_id)
    published = result.get("platforms_published", [])
    return f"Job #{job_id} approved and published to: {', '.join(published)}"


def _reject(args: list[str]) -> str:
    if not args:
        return "Usage: reject <job_id>"
    job_id = int(args[0])
    db.update_job_status(job_id, JobStatus.QUEUED, "chief", "Rejected by user — re-queued")
    return f"Job #{job_id} rejected and re-queued."


def _report(args: list[str], manager) -> str:
    report_type = args[0] if args else "daily"
    result = manager.run_report(report_type)
    if report_type == "daily":
        return (
            f"📊 Daily Report — {result['date']}\n"
            f"  Jobs: {result['jobs']['completed']} completed, {result['jobs']['failed']} failed\n"
            f"  Quality: avg {result['quality']['avg_score']}/10, "
            f"pass rate {result['quality']['pass_rate']}\n"
            f"  Avg pipeline time: {result['avg_pipeline_time_sec']}s"
        )
    return f"Report generated: {report_type}"


def _health(manager) -> str:
    h = manager.run_health_check()
    lines = [f"🏥 Health: {h['health']['overall_status'].upper()}"]
    for bot in h["bots"]:
        icon = {"healthy": "✅", "degraded": "⚠️", "stuck": "🔄", "failed": "❌"}.get(
            bot["health"], "❓"
        )
        line = f"  {icon} {bot['display_name']}: {bot['state']}"
        if bot["notes"]:
            line += f" ({'; '.join(bot['notes'])})"
        lines.append(line)
    if h["stuck_jobs"]:
        lines.append(f"\n⚠️ {len(h['stuck_jobs'])} stuck jobs:")
        for sj in h["stuck_jobs"]:
            lines.append(f"  Job #{sj['job_id']}: {sj['status']} at {sj['current_bot']}")
    return "\n".join(lines)


def _retry(args: list[str], manager) -> str:
    if not args:
        return "Usage: retry <job_id>"
    job_id = int(args[0])
    job = db.get_job(job_id)
    if not job:
        return f"Job #{job_id} not found."
    db.update_job_status(job_id, JobStatus.QUEUED, "chief", "Manual retry")
    return f"Job #{job_id} re-queued for retry."


def _run_analytics(args: list[str], manager) -> str:
    mode = args[0] if args else "daily"
    if mode == "daily":
        result = manager.strategist.daily_check()
        return f"Analytics: {result['analytics_pulled']} records updated, {len(result['publishing_gaps'])} gaps"
    elif mode == "weekly":
        result = manager.strategist.weekly_analysis()
        return f"Weekly analysis: {result['insights_generated']} insights generated"
    return f"Unknown analytics mode: {mode}"


def _bots() -> str:
    bots = db.get_all_bot_status()
    lines = ["🤖 Bot Status:"]
    for bot in bots:
        icon = {"idle": "🟢", "working": "🔵", "failed": "🔴", "stuck": "🟡"}.get(
            bot["state"], "⚪"
        )
        lines.append(
            f"  {icon} {bot['display_name']}: {bot['state']}"
            f" | Processed: {bot['total_jobs_processed']}"
            f" | Errors: {bot['total_errors']}"
            f" | Avg: {bot['avg_processing_time_sec']:.1f}s"
        )
    return "\n".join(lines)
