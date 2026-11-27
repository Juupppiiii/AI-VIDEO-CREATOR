"""
Core Orchestrator — the main entry point for the AI Content Crew pipeline.
Watches the queue/ directory for new videos and coordinates all bots via Chief.

Usage:
    python -m core.orchestrator
"""

from __future__ import annotations

import sys
import time
import threading
from pathlib import Path
from datetime import datetime

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from apscheduler.schedulers.background import BackgroundScheduler

from core.config import settings
from core.database import db
from core.logger import get_logger, log_error
from bots.manager.manager import ManagerBot

log = get_logger("orchestrator")


class VideoDropHandler(FileSystemEventHandler):
    """
    Watches queue/ directory for new video files.
    When a video is dropped in, creates a job and queues it for processing.
    """

    def __init__(self, manager: ManagerBot):
        self.manager = manager
        self._processing = set()

    def on_created(self, event):
        if event.is_directory:
            return

        path = Path(event.src_path)
        if path.suffix.lower() not in settings.pipeline.video_extensions:
            return

        # Debounce: wait for file to finish copying
        if str(path) in self._processing:
            return
        self._processing.add(str(path))

        # Start processing in a separate thread to not block the watcher
        thread = threading.Thread(
            target=self._handle_new_video,
            args=(path,),
            daemon=True,
        )
        thread.start()

    def _handle_new_video(self, path: Path):
        """Handle a newly detected video file."""
        try:
            # Wait for file to finish writing (check stable size)
            _wait_for_stable_file(path)

            log.info("New video detected: %s", path.name)
            job_id = db.create_job(str(path))
            log.info("Job #%d created for %s", job_id, path.name)

            # Process through the pipeline
            result = self.manager.process_job(job_id)
            log.info("Job #%d finished: %s", job_id,
                     result.get("final_status", "unknown"))

        except Exception as e:
            log_error("orchestrator", e, f"Failed to process {path.name}")
        finally:
            self._processing.discard(str(path))


def _wait_for_stable_file(path: Path, check_interval: float = 2.0,
                          max_wait: float = 120.0):
    """Wait until a file's size stops changing (copy complete)."""
    start = time.time()
    last_size = -1
    while time.time() - start < max_wait:
        if not path.exists():
            raise FileNotFoundError(f"File disappeared: {path}")
        current_size = path.stat().st_size
        if current_size == last_size and current_size > 0:
            return  # File is stable
        last_size = current_size
        time.sleep(check_interval)
    log.warning("File %s may not be fully copied (waited %ds)", path.name, max_wait)


class CrewOrchestrator:
    """
    Main orchestrator — starts the pipeline system:
      1. Initialize database
      2. Start file watcher on queue/ directory
      3. Schedule periodic tasks (analytics, reports)
      4. Process any queued jobs from previous runs
    """

    def __init__(self):
        self.manager = ManagerBot()
        self.observer: Observer | None = None
        self.scheduler: BackgroundScheduler | None = None
        self._running = False

    def start(self):
        """Start the full pipeline system."""
        log.info("=" * 60)
        log.info("AI Content Crew — Starting Pipeline")
        log.info("=" * 60)

        # Initialize database
        db.initialize()
        log.info("Database ready")

        # Process any leftover queued jobs
        self._process_queued_jobs()

        # Start file watcher
        self._start_watcher()

        # Start scheduled tasks
        self._start_scheduler()

        self._running = True
        log.info("Pipeline is running. Drop videos in: %s", settings.pipeline.queue_dir)
        log.info("Dashboard: http://%s:%d", settings.dashboard.host, settings.dashboard.port)
        log.info("Press Ctrl+C to stop")

        try:
            while self._running:
                time.sleep(1)
        except KeyboardInterrupt:
            log.info("Shutting down...")
            self.stop()

    def stop(self):
        """Graceful shutdown."""
        self._running = False
        if self.observer:
            self.observer.stop()
            self.observer.join()
            log.info("File watcher stopped")
        if self.scheduler:
            self.scheduler.shutdown(wait=False)
            log.info("Scheduler stopped")
        db.close()
        log.info("AI Content Crew — Shutdown complete")

    def _start_watcher(self):
        """Start watching queue/ directory for new videos."""
        handler = VideoDropHandler(self.manager)
        self.observer = Observer()
        self.observer.schedule(handler, str(settings.pipeline.queue_dir), recursive=False)
        self.observer.start()
        log.info("Watching for new videos in: %s", settings.pipeline.queue_dir)

    def _start_scheduler(self):
        """Schedule periodic tasks."""
        self.scheduler = BackgroundScheduler()

        # Daily analytics check at 6 AM
        self.scheduler.add_job(
            self._run_daily_check,
            "cron", hour=6, minute=0,
            id="daily_analytics",
        )

        # Weekly analysis every Monday at 7 AM
        self.scheduler.add_job(
            self._run_weekly_analysis,
            "cron", day_of_week="mon", hour=7, minute=0,
            id="weekly_analysis",
        )

        # Monthly report on the 1st at 8 AM
        self.scheduler.add_job(
            self._run_monthly_report,
            "cron", day=1, hour=8, minute=0,
            id="monthly_report",
        )

        # Daily system report at 11 PM
        self.scheduler.add_job(
            self._run_daily_report,
            "cron", hour=23, minute=0,
            id="daily_report",
        )

        self.scheduler.start()
        log.info("Scheduler started: daily/weekly/monthly tasks active")

    def _process_queued_jobs(self):
        """Process any jobs that were queued before startup."""
        queued = db.get_jobs_by_status("queued")
        if queued:
            log.info("Found %d queued jobs from previous session", len(queued))
            for job in queued:
                try:
                    self.manager.process_job(job["id"])
                except Exception as e:
                    log_error("orchestrator", e, f"Failed to process queued job #{job['id']}")

    def _run_daily_check(self):
        try:
            self.manager.strategist.daily_check()
        except Exception as e:
            log_error("orchestrator", e, "Daily analytics check failed")

    def _run_weekly_analysis(self):
        try:
            self.manager.strategist.weekly_analysis()
        except Exception as e:
            log_error("orchestrator", e, "Weekly analysis failed")

    def _run_monthly_report(self):
        try:
            self.manager.strategist.monthly_report()
            self.manager.run_report("monthly")
        except Exception as e:
            log_error("orchestrator", e, "Monthly report failed")

    def _run_daily_report(self):
        try:
            self.manager.run_report("daily")
        except Exception as e:
            log_error("orchestrator", e, "Daily report failed")


def main():
    """Entry point."""
    orchestrator = CrewOrchestrator()
    orchestrator.start()


if __name__ == "__main__":
    main()
