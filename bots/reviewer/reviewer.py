"""
Bot 2 "Quinn" — Quality Reviewer
Scores edited videos on hook/pacing/audio/subtitle/visual (1-10).
Minimum 7/10 to pass. Rejects go back to Bot 1 with fix notes.
"""

from __future__ import annotations

import time
from pathlib import Path

from core.config import settings
from core.database import db, JobStatus
from core.logger import get_logger, log_job_event, log_error
from bots.editor.effects import extract_frames, get_duration, get_resolution
from bots.reviewer.scoring import score_video, check_banned_words
from bots.reviewer.vision_check import analyze_frames

log = get_logger("quinn")

BOT_NAME = "quinn"


class ReviewerBot:
    """
    Bot 2 — Quinn: Reviews edited videos for quality.
    
    Review pipeline:
      1. Extract key frames for visual analysis
      2. Run LLaVA on frames
      3. Score via Llama (hook, pacing, audio, subtitle, visual)
      4. Check banned words in transcript
      5. Pass (≥7) or Reject with specific notes
    """

    def __init__(self):
        self.name = BOT_NAME
        self.min_score = settings.pipeline.min_quality_score
        self.work_dir = settings.pipeline.output_dir / "_quinn_work"
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def review(self, job_id: int) -> dict:
        """
        Full quality review of an edited video.
        Returns review result dict with scores and pass/fail.
        """
        start_time = time.time()
        timing_id = db.start_timing(job_id, self.name)
        db.update_bot_status(self.name, "working", job_id)
        db.update_job_status(job_id, JobStatus.REVIEWING, self.name, "Starting review")

        job = db.get_job(job_id)
        video_path = job["output_file"]
        log_job_event(self.name, job_id, "REVIEW_START", video_path)

        try:
            # Get video info
            duration = get_duration(video_path)
            w, h = get_resolution(video_path)
            resolution = f"{w}x{h}"

            # Get transcript from job metadata
            metadata = {}
            if job.get("metadata"):
                import json
                try:
                    metadata = json.loads(job["metadata"])
                except (json.JSONDecodeError, TypeError):
                    pass
            transcript = metadata.get("transcript", "")

            # Step 1: Extract frames for visual analysis
            log_job_event(self.name, job_id, "STEP", "Extracting frames")
            frame_dir = str(self.work_dir / f"frames_{job_id}")
            frames = extract_frames(video_path, frame_dir, interval_sec=5.0)

            # Step 2: Visual analysis via LLaVA
            log_job_event(self.name, job_id, "STEP", "Visual analysis (LLaVA)")
            frame_analysis = ""
            if frames:
                try:
                    frame_analysis = analyze_frames(frames, max_frames=3)
                except Exception as e:
                    log.warning("Vision analysis failed, continuing without it: %s", e)
                    frame_analysis = "Vision analysis unavailable"

            # Step 3: Score via Llama
            log_job_event(self.name, job_id, "STEP", "Scoring (Llama)")
            scores = score_video(
                duration=duration,
                resolution=resolution,
                transcript=transcript,
                frame_analysis=frame_analysis,
            )

            # Step 4: Check banned words
            banned_found = check_banned_words(transcript)
            if banned_found:
                scores["feedback"] += f"\n⚠️ Banned words found in transcript: {', '.join(banned_found)}"
                # Penalize subtitle score for banned words
                scores["subtitle"] = max(1, scores["subtitle"] - 2)
                scores["overall"] = round(
                    sum(scores[k] for k in ("hook", "pacing", "audio", "subtitle", "visual")) / 5, 1
                )

            # Step 5: Pass/Fail decision
            passed = scores["overall"] >= self.min_score
            scores["passed"] = passed

            # Determine review round
            existing_reviews = db.conn.execute(
                "SELECT COUNT(*) FROM quality_scores WHERE job_id = ?", (job_id,)
            ).fetchone()[0]
            review_round = existing_reviews + 1

            # Save scores to database
            db.save_quality_score(
                job_id=job_id,
                scores=scores,
                passed=passed,
                notes=scores.get("feedback", ""),
                frame_analysis=frame_analysis,
                review_round=review_round,
            )

            # Update job status
            duration_sec = time.time() - start_time
            if passed:
                db.update_job_status(
                    job_id, JobStatus.WRITING, self.name,
                    f"PASSED ({scores['overall']}/10) — moving to writer",
                )
                log_job_event(self.name, job_id, "REVIEW_PASSED",
                             f"Score: {scores['overall']}/10")
            else:
                db.update_job_status(
                    job_id, JobStatus.REJECTED, self.name,
                    f"REJECTED ({scores['overall']}/10)",
                    rejection_notes=scores.get("feedback", ""),
                )
                log_job_event(self.name, job_id, "REVIEW_REJECTED",
                             f"Score: {scores['overall']}/10 — {scores.get('feedback', '')[:200]}")

            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration_sec)

            # Cleanup frame directory
            import shutil
            shutil.rmtree(frame_dir, ignore_errors=True)

            return {
                "passed": passed,
                "scores": scores,
                "frame_analysis": frame_analysis,
                "review_round": review_round,
                "banned_words": banned_found,
            }

        except Exception as e:
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "failed", job_id)
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, f"Job #{job_id} review failed")
            raise
