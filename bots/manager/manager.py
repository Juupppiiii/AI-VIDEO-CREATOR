"""
Bot 6 "Chief" — Manager & Orchestrator
Coordinates all bots, monitors pipeline health, handles failures,
generates reports, and runs the dashboard.
"""

from __future__ import annotations

import json
import time
from datetime import datetime

from core.config import settings
from core.database import db, JobStatus
from core.logger import get_logger, log_job_event, log_error
from bots.manager.monitor import check_all_bots, detect_stuck_jobs, health_report
from bots.manager.reporter import daily_report, weekly_report, monthly_report
from bots.manager.commands import execute_command

log = get_logger("chief")

BOT_NAME = "chief"


class ManagerBot:
    """
    Bot 6 — Chief: Oversees the entire pipeline.
    
    Responsibilities:
      - Route jobs through the pipeline
      - Monitor bot health
      - Handle failures and retries
      - Generate reports
      - Provide command interface
    """

    def __init__(self):
        self.name = BOT_NAME
        self.max_retries = settings.pipeline.max_retries
        # Lazy-load bot instances
        self._editor = None
        self._reviewer = None
        self._writer = None
        self._publisher = None
        self._strategist = None

    @property
    def editor(self):
        if self._editor is None:
            from bots.editor.editor import EditorBot
            self._editor = EditorBot()
        return self._editor

    @property
    def reviewer(self):
        if self._reviewer is None:
            from bots.reviewer.reviewer import ReviewerBot
            self._reviewer = ReviewerBot()
        return self._reviewer

    @property
    def writer(self):
        if self._writer is None:
            from bots.writer.writer import WriterBot
            self._writer = WriterBot()
        return self._writer

    @property
    def publisher(self):
        if self._publisher is None:
            from bots.publisher.publisher import PublisherBot
            self._publisher = PublisherBot()
        return self._publisher

    @property
    def strategist(self):
        if self._strategist is None:
            from bots.strategist.strategist import StrategistBot
            self._strategist = StrategistBot()
        return self._strategist

    def process_job(self, job_id: int) -> dict:
        """
        Run a single job through the full pipeline.
        Chief coordinates each step and handles failures.
        """
        db.update_bot_status(self.name, "working", job_id)
        log_job_event(self.name, job_id, "PIPELINE_START", "Chief coordinating job")
        start_time = time.time()
        result = {"job_id": job_id, "steps": []}

        try:
            # ── Step 1: Edit (Bot 1 — Eddie) ────────────────────
            log_job_event(self.name, job_id, "DISPATCH", "→ Eddie (Editor)")
            edit_result = self.editor.process(job_id)
            result["steps"].append({"bot": "eddie", "status": "done", "data": edit_result})

            # ── Step 2: Review (Bot 2 — Quinn) ──────────────────
            review_passed = False
            review_round = 0
            while not review_passed and review_round < self.max_retries:
                review_round += 1
                log_job_event(self.name, job_id, "DISPATCH",
                             f"→ Quinn (Reviewer) — round {review_round}")
                review_result = self.reviewer.review(job_id)
                result["steps"].append({
                    "bot": "quinn", "status": "done",
                    "round": review_round, "data": review_result,
                })

                if review_result["passed"]:
                    review_passed = True
                else:
                    if review_round < self.max_retries:
                        log_job_event(self.name, job_id, "REJECTION",
                                     f"Round {review_round} rejected — sending back to Eddie")
                        job = db.get_job(job_id)
                        notes = job.get("rejection_notes", "")
                        self.editor.reprocess_with_notes(job_id, notes)
                    else:
                        log_job_event(self.name, job_id, "MAX_RETRIES",
                                     "Quality review failed after max retries")
                        db.update_job_status(
                            job_id, JobStatus.DEAD_LETTER, self.name,
                            f"Failed quality review after {review_round} attempts",
                        )
                        result["final_status"] = "dead_letter"
                        return result

            # ── Step 3: Write (Bot 3 — Max) ─────────────────────
            # Save transcript to job metadata before writing
            self._save_transcript(job_id, edit_result)

            log_job_event(self.name, job_id, "DISPATCH", "→ Max (Writer)")
            write_result = self.writer.write(job_id)
            result["steps"].append({"bot": "max", "status": "done", "data": write_result})

            # ── Step 3.5: Human approval gate (optional) ────────
            if settings.pipeline.require_human_approval:
                log_job_event(self.name, job_id, "APPROVAL_GATE",
                             "Waiting for human approval")
                result["awaiting_approval"] = True
                result["final_status"] = "awaiting_approval"
                return result

            # ── Step 4: Publish (Bot 4 — Dash) ──────────────────
            publish_result = self._publish_job(job_id)
            result["steps"].append({"bot": "dash", "status": "done", "data": publish_result})

            # ── Step 5: Track (Bot 5 — Nova) ────────────────────
            # Analytics will be pulled later (48hr delay)
            db.update_job_status(
                job_id, JobStatus.COMPLETED, self.name,
                "Pipeline complete — tracking analytics",
            )
            result["final_status"] = "completed"

            duration = time.time() - start_time
            log_job_event(self.name, job_id, "PIPELINE_COMPLETE",
                         f"Total time: {duration:.1f}s")

        except Exception as e:
            duration = time.time() - start_time
            log_error(self.name, e, f"Job #{job_id} pipeline failed at {duration:.1f}s")
            db.update_job_status(job_id, JobStatus.FAILED, self.name, str(e))
            result["final_status"] = "failed"
            result["error"] = str(e)

        finally:
            db.update_bot_status(self.name, "idle")

        return result

    def publish_approved_job(self, job_id: int) -> dict:
        """Resume publishing after human approval."""
        job = db.get_job(job_id)
        if job["status"] != JobStatus.AWAITING_APPROVAL:
            raise ValueError(f"Job #{job_id} is not awaiting approval (status: {job['status']})")

        log_job_event(self.name, job_id, "APPROVAL", "Human approved — publishing")
        return self._publish_job(job_id)

    def _publish_job(self, job_id: int) -> dict:
        """Execute the publish step."""
        log_job_event(self.name, job_id, "DISPATCH", "→ Dash (Publisher)")
        publish_result = self.publisher.publish(job_id)

        if publish_result["all_success"]:
            db.update_job_status(
                job_id, JobStatus.TRACKING, self.name,
                "Published — tracking begins in 48h",
            )
        return publish_result

    def _save_transcript(self, job_id: int, edit_result: dict):
        """Save transcript to job metadata for downstream bots."""
        transcript = edit_result.get("transcript", "")
        if transcript:
            job = db.get_job(job_id)
            metadata = json.loads(job.get("metadata", "{}"))
            metadata["transcript"] = transcript
            metadata.update(edit_result.get("metadata", {}))
            db.conn.execute(
                "UPDATE jobs SET metadata = ? WHERE id = ?",
                (json.dumps(metadata), job_id),
            )
            db.conn.commit()

    def run_health_check(self) -> dict:
        """Run a full system health check."""
        return {
            "bots": check_all_bots(),
            "stuck_jobs": detect_stuck_jobs(),
            "health": health_report(),
        }

    def run_report(self, report_type: str = "daily") -> dict:
        """Generate a report on demand."""
        if report_type == "daily":
            return daily_report()
        elif report_type == "weekly":
            return weekly_report()
        elif report_type == "monthly":
            return monthly_report()
        else:
            raise ValueError(f"Unknown report type: {report_type}")

    def handle_command(self, command: str) -> str:
        """Process a command from the user via dashboard/CLI."""
        return execute_command(command, self)
