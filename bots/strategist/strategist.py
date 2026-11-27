"""
Bot 5 "Nova" — Strategist
Pulls analytics, finds patterns, maintains content calendar,
and feeds insights back to other bots (the learning loop).

Runs on schedule:
  - Daily quick check: pull analytics, spot anomalies
  - Weekly deep analysis: generate insights, update calendar
  - Monthly strategy report: comprehensive performance review
"""

from __future__ import annotations

import time
from datetime import datetime

from core.database import db
from core.logger import get_logger, log_job_event, log_error
from bots.strategist.analytics import pull_all_pending_analytics, get_performance_summary
from bots.strategist.insights import generate_insights
from bots.strategist.calendar import get_calendar, get_publishing_gaps, suggest_topics
from bots.strategist.learning import compile_all_guidance

log = get_logger("nova")

BOT_NAME = "nova"


class StrategistBot:
    """
    Bot 5 — Nova: Analytics and strategy engine.
    
    Three operating modes:
      - daily_check: Quick analytics pull + anomaly detection
      - weekly_analysis: Deep dive + insight generation + calendar update
      - monthly_report: Comprehensive strategy report
    """

    def __init__(self):
        self.name = BOT_NAME

    def daily_check(self) -> dict:
        """
        Daily quick check:
        1. Pull analytics for published videos (48h+ old)
        2. Check for performance anomalies
        3. Update bot guidance
        """
        start_time = time.time()
        db.update_bot_status(self.name, "working")
        log.info("Starting daily analytics check")

        try:
            # Pull fresh analytics
            analytics_results = pull_all_pending_analytics(min_hours=48)

            # Compile guidance for other bots
            guidance = compile_all_guidance()

            # Check for publishing gaps
            gaps = get_publishing_gaps(days=3)
            if gaps:
                log.warning("Publishing gaps detected: %s", gaps)

            duration = time.time() - start_time
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration)

            result = {
                "type": "daily_check",
                "analytics_pulled": len(analytics_results),
                "publishing_gaps": gaps,
                "guidance": guidance,
                "duration_sec": round(duration, 1),
            }

            log.info("Daily check complete: %d analytics updated, %d gaps found",
                     len(analytics_results), len(gaps))
            return result

        except Exception as e:
            db.update_bot_status(self.name, "failed")
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, "Daily check failed")
            raise

    def weekly_analysis(self) -> dict:
        """
        Weekly deep analysis:
        1. Pull all pending analytics
        2. Generate AI-powered insights
        3. Update content calendar with suggestions
        4. Produce weekly summary
        """
        start_time = time.time()
        db.update_bot_status(self.name, "working")
        log.info("Starting weekly deep analysis")

        try:
            # Pull analytics
            analytics_results = pull_all_pending_analytics(min_hours=24)

            # Generate AI insights
            insights = generate_insights(period="7 days")

            # Get topic suggestions
            suggestions = suggest_topics(count=5)

            # Find gaps
            gaps = get_publishing_gaps(days=7)

            # Get performance summary
            summary = get_performance_summary(days=7)

            # Compile guidance
            guidance = compile_all_guidance()

            duration = time.time() - start_time
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration)

            result = {
                "type": "weekly_analysis",
                "analytics_pulled": len(analytics_results),
                "insights_generated": len(insights),
                "insights": insights,
                "suggestions": suggestions,
                "publishing_gaps": gaps,
                "performance_summary": summary,
                "guidance": guidance,
                "duration_sec": round(duration, 1),
            }

            # Save as report
            db.save_report(
                report_type="weekly_analysis",
                summary=f"Weekly: {len(insights)} insights, {len(analytics_results)} analytics updated",
                data=result,
            )

            log.info("Weekly analysis complete: %d insights generated", len(insights))
            return result

        except Exception as e:
            db.update_bot_status(self.name, "failed")
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, "Weekly analysis failed")
            raise

    def monthly_report(self) -> dict:
        """
        Monthly comprehensive strategy report:
        1. Full 30-day analytics review
        2. Deep insight generation
        3. Strategy recommendations
        4. Next month content plan
        """
        start_time = time.time()
        db.update_bot_status(self.name, "working")
        log.info("Starting monthly strategy report")

        try:
            analytics_results = pull_all_pending_analytics(min_hours=12)
            insights = generate_insights(period="30 days")
            summary = get_performance_summary(days=30)
            suggestions = suggest_topics(count=10)
            calendar = get_calendar(days_ahead=30)
            guidance = compile_all_guidance()

            duration = time.time() - start_time
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration)

            result = {
                "type": "monthly_report",
                "period": "30 days",
                "analytics_pulled": len(analytics_results),
                "insights": insights,
                "performance_summary": summary,
                "suggestions": suggestions,
                "calendar": calendar,
                "guidance": guidance,
                "duration_sec": round(duration, 1),
            }

            db.save_report(
                report_type="monthly_report",
                summary=f"Monthly: {len(insights)} insights, {sum(s.get('video_count', 0) for s in summary.values() if isinstance(s, dict))} videos analyzed",
                data=result,
            )

            log.info("Monthly report complete")
            return result

        except Exception as e:
            db.update_bot_status(self.name, "failed")
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, "Monthly report failed")
            raise

    def track_job(self, job_id: int) -> dict:
        """
        Track analytics for a specific published job.
        Called by the pipeline after publishing.
        """
        start_time = time.time()
        timing_id = db.start_timing(job_id, self.name)
        db.update_bot_status(self.name, "working", job_id)

        try:
            records = db.get_publish_records(job_id)
            tracked = []

            for record in records:
                if record["status"] != "published" or not record["platform_video_id"]:
                    continue

                from bots.strategist.analytics import _pull_youtube, _pull_facebook

                if record["platform"] == "youtube_shorts":
                    data = _pull_youtube(record["platform_video_id"])
                elif record["platform"] == "facebook_reels":
                    data = _pull_facebook(record["platform_video_id"])
                else:
                    continue

                if data:
                    db.save_analytics(record["id"], record["platform"], data)
                    tracked.append({"platform": record["platform"], "data": data})

            duration = time.time() - start_time
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration)

            return {"tracked": tracked}

        except Exception as e:
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "failed", job_id)
            log_error(self.name, e, f"Job #{job_id} tracking failed")
            raise
