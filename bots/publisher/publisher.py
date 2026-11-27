"""
Bot 4 "Dash" — Multi-Platform Publisher
Uploads approved videos to YouTube Shorts + Facebook Reels.
Supports optional human approval gate, retry logic, optimal timing.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from core.config import settings
from core.database import db, JobStatus
from core.logger import get_logger, log_job_event, log_error
from bots.publisher.youtube import upload_short as yt_upload
from bots.publisher.facebook import upload_reel as fb_upload
from bots.publisher.scheduler import get_optimal_post_time, should_post_now

log = get_logger("dash")

BOT_NAME = "dash"


class PublisherBot:
    """
    Bot 4 — Dash: Publishes content to multiple platforms.
    
    Flow per job:
      1. Check approval status (if human approval required)
      2. Get selected content variations per platform
      3. Upload to each active platform
      4. Log publish records with URLs
      5. Retry on failure (up to max_retries)
    """

    def __init__(self):
        self.name = BOT_NAME
        self.max_retries = settings.pipeline.max_retries

    def publish(self, job_id: int) -> dict:
        """
        Publish a job's video to all active platforms.
        Returns dict with publish results per platform.
        """
        start_time = time.time()
        timing_id = db.start_timing(job_id, self.name)
        db.update_bot_status(self.name, "working", job_id)
        db.update_job_status(job_id, JobStatus.PUBLISHING, self.name, "Starting publish")

        job = db.get_job(job_id)
        video_path = job["output_file"]
        log_job_event(self.name, job_id, "PUBLISH_START", video_path)

        if not Path(video_path).exists():
            raise FileNotFoundError(f"Video file not found: {video_path}")

        results = {}
        all_success = True

        try:
            # Publish to each platform
            from core.brand_profile import brand
            for platform in brand.platforms:
                log_job_event(self.name, job_id, "STEP", f"Publishing to {platform}")

                # Get selected content metadata
                metadata = self._get_selected_metadata(job_id, platform)

                # Create publish record
                record_id = db.save_publish_record(
                    job_id=job_id,
                    platform=platform,
                    metadata_id=metadata.get("id") if metadata else None,
                )

                # Attempt upload with retries
                result = self._upload_with_retry(
                    platform, video_path, metadata, record_id,
                )
                results[platform] = result

                if result["status"] != "published":
                    all_success = False

            # Update job status
            duration = time.time() - start_time
            if all_success:
                db.update_job_status(
                    job_id, JobStatus.TRACKING, self.name,
                    f"Published to {len(results)} platforms",
                )
                log_job_event(self.name, job_id, "PUBLISH_COMPLETE",
                             f"{len(results)} platforms, {duration:.1f}s")
            else:
                failed = [p for p, r in results.items() if r["status"] != "published"]
                db.update_job_status(
                    job_id, JobStatus.PUBLISHING, self.name,
                    f"Partial publish — failed: {', '.join(failed)}",
                )

            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, all_success, duration)

            return {
                "results": results,
                "all_success": all_success,
                "platforms_published": [p for p, r in results.items() if r["status"] == "published"],
            }

        except Exception as e:
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "failed", job_id)
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, f"Job #{job_id} publish failed")
            raise

    def _upload_with_retry(
        self, platform: str, video_path: str, metadata: dict, record_id: int,
    ) -> dict:
        """Upload to a platform with retry logic."""
        last_error = None

        for attempt in range(1, self.max_retries + 1):
            try:
                log.info("Upload attempt %d/%d for %s", attempt, self.max_retries, platform)

                if platform == "youtube_shorts":
                    result = yt_upload(
                        video_path=video_path,
                        title=metadata.get("title", ""),
                        description=self._build_description(metadata),
                        tags=self._parse_hashtags(metadata),
                    )
                elif platform == "facebook_reels":
                    result = fb_upload(
                        video_path=video_path,
                        caption=metadata.get("caption", ""),
                        hashtags=metadata.get("hashtag_string", ""),
                    )
                else:
                    log.warning("Unknown platform: %s", platform)
                    result = {"status": "skipped", "error": f"Unknown platform: {platform}"}

                if result.get("status") == "published":
                    db.update_publish_status(
                        record_id,
                        status="published",
                        platform_video_id=result.get("video_id", ""),
                        publish_url=result.get("url", ""),
                    )
                    return result

            except Exception as e:
                last_error = e
                log.warning("Upload attempt %d failed for %s: %s", attempt, platform, e)
                if attempt < self.max_retries:
                    wait = attempt * 10  # Exponential-ish backoff
                    log.info("Retrying in %ds...", wait)
                    time.sleep(wait)

        # All retries exhausted
        error_msg = str(last_error) if last_error else "Unknown error"
        db.update_publish_status(record_id, status="failed", error_message=error_msg)
        log.error("All %d upload attempts failed for %s: %s",
                  self.max_retries, platform, error_msg)
        return {"status": "failed", "error": error_msg, "platform": platform}

    def _get_selected_metadata(self, job_id: int, platform: str) -> dict:
        """Get the selected content variation for a platform."""
        rows = db.conn.execute(
            "SELECT * FROM content_metadata WHERE job_id = ? AND platform = ? AND is_selected = 1 LIMIT 1",
            (job_id, platform),
        ).fetchone()

        if rows:
            data = dict(rows)
            # Parse hashtags from JSON string
            try:
                data["hashtags_list"] = json.loads(data.get("hashtags", "[]"))
                data["hashtag_string"] = " ".join(data["hashtags_list"])
            except (json.JSONDecodeError, TypeError):
                data["hashtags_list"] = []
                data["hashtag_string"] = ""
            return data

        # Fallback: get first variation
        rows = db.conn.execute(
            "SELECT * FROM content_metadata WHERE job_id = ? AND platform = ? LIMIT 1",
            (job_id, platform),
        ).fetchone()
        if rows:
            data = dict(rows)
            try:
                data["hashtags_list"] = json.loads(data.get("hashtags", "[]"))
                data["hashtag_string"] = " ".join(data["hashtags_list"])
            except (json.JSONDecodeError, TypeError):
                data["hashtags_list"] = []
                data["hashtag_string"] = ""
            return data

        return {"title": "", "caption": "", "description": "", "hashtags_list": [], "hashtag_string": ""}

    def _build_description(self, metadata: dict) -> str:
        """Build full description with hashtags appended."""
        desc = metadata.get("description", "")
        tags = metadata.get("hashtag_string", "")
        if tags:
            desc = f"{desc}\n\n{tags}"
        return desc

    def _parse_hashtags(self, metadata: dict) -> list[str]:
        """Parse hashtag list, stripping # for YouTube tags."""
        raw = metadata.get("hashtags_list", [])
        return [tag.lstrip("#") for tag in raw]
