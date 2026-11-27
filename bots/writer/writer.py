"""
Bot 3 "Max" — Content Writer
Generates titles, captions, descriptions, and hashtags.
Reads brand profile + Bot 5 insights for data-driven output.
Produces 2-3 A/B variations per platform.
"""

from __future__ import annotations

import json
import time

from core.config import settings
from core.database import db, JobStatus
from core.model_manager import model_manager
from core.brand_profile import brand
from core.logger import get_logger, log_job_event, log_error
from bots.writer.platform_rules import get_rules, get_active_platforms, format_for_platform
from bots.writer.ab_testing import select_best_variation

log = get_logger("max")

BOT_NAME = "max"

WRITER_PROMPT = """You are Max, an expert short-form content writer.
Generate engaging titles, captions, descriptions, and hashtags for a video.

{brand_context}

VIDEO TRANSCRIPT:
{transcript}

{insights_context}

PLATFORM: {platform} ({platform_display})
PLATFORM RULES:
{platform_tips}

TASK: Generate {num_variations} variations. Each variation should use a different hook/style approach.

{variation_styles}

Respond ONLY with valid JSON in this format:
{{
    "variations": [
        {{
            "title": "<title or empty if platform doesn't use titles>",
            "caption": "<the main text/caption>",
            "description": "<longer description with keywords>",
            "hashtags": ["#tag1", "#tag2", "#tag3"],
            "hook_style": "<which hook pattern this uses>"
        }}
    ]
}}
"""


class WriterBot:
    """
    Bot 3 — Max: Generates platform-optimized content metadata.
    
    For each job:
      1. Read brand profile + recent insights
      2. Generate 2-3 variations per platform
      3. Store all variations in DB
      4. Select best variation for publishing
    """

    def __init__(self):
        self.name = BOT_NAME
        self.num_variations = 3

    def write(self, job_id: int) -> dict:
        """
        Generate content metadata for all active platforms.
        Returns dict with selected variations per platform.
        """
        start_time = time.time()
        timing_id = db.start_timing(job_id, self.name)
        db.update_bot_status(self.name, "working", job_id)
        db.update_job_status(job_id, JobStatus.WRITING, self.name, "Generating content")

        job = db.get_job(job_id)
        log_job_event(self.name, job_id, "WRITE_START", "Generating metadata")

        try:
            # Get transcript from job metadata
            transcript = self._get_transcript(job)
            if not transcript:
                transcript = "(No transcript available — write based on general content)"

            # Get recent insights from Bot 5
            insights = self._get_insights_context()

            platforms = get_active_platforms()
            results = {}

            with model_manager.load_llama() as model_name:
                for platform in platforms:
                    log_job_event(self.name, job_id, "STEP",
                                 f"Writing for {platform}")

                    variations = self._generate_variations(
                        model_name, job_id, platform, transcript, insights,
                    )
                    results[platform] = variations

            # Select best variation per platform
            selected = {}
            for platform in platforms:
                best = select_best_variation(job_id, platform)
                if best:
                    selected[platform] = best

            # Update job status
            duration = time.time() - start_time
            if settings.pipeline.require_human_approval:
                next_status = JobStatus.AWAITING_APPROVAL
                msg = "Content ready — awaiting human approval"
            else:
                next_status = JobStatus.PUBLISHING
                msg = "Content ready — moving to publisher"

            db.update_job_status(job_id, next_status, self.name, msg)
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration)

            log_job_event(self.name, job_id, "WRITE_COMPLETE",
                         f"{len(results)} platforms, {duration:.1f}s")

            return {
                "platforms": results,
                "selected": selected,
                "total_variations": sum(len(v) for v in results.values()),
            }

        except Exception as e:
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "failed", job_id)
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, f"Job #{job_id} writing failed")
            raise

    def _generate_variations(
        self, model_name: str, job_id: int, platform: str,
        transcript: str, insights: str,
    ) -> list[dict]:
        """Generate content variations for a single platform."""
        import ollama

        rules = get_rules(platform)
        hook_patterns = brand.hook_patterns

        # Build variation style instructions
        styles = []
        for i, pattern in enumerate(hook_patterns[: self.num_variations]):
            styles.append(f"Variation {i+1}: Use a '{pattern}' hook style")
        variation_styles = "\n".join(styles)

        prompt = WRITER_PROMPT.format(
            brand_context=brand.to_prompt_context(),
            transcript=transcript[:2000],
            insights_context=insights,
            platform=platform,
            platform_display=rules["display_name"],
            platform_tips="\n".join(f"- {t}" for t in rules["tips"]),
            num_variations=self.num_variations,
            variation_styles=variation_styles,
        )

        response = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.8},  # Higher temp for creative variety
        )

        raw = response["message"]["content"]
        variations = self._parse_variations(raw, platform)

        # Save all variations to database
        saved = []
        for i, var in enumerate(variations):
            formatted = format_for_platform(
                platform, var["title"], var["caption"],
                var["description"], var["hashtags"],
            )
            mid = db.save_content_metadata(
                job_id=job_id,
                platform=platform,
                title=formatted["title"],
                caption=formatted["caption"],
                description=formatted["description"],
                hashtags=formatted["hashtags"],
                variation_index=i,
            )
            formatted["id"] = mid
            saved.append(formatted)

        log.info("Generated %d variations for %s", len(saved), platform)
        return saved

    def _parse_variations(self, response: str, platform: str) -> list[dict]:
        """Parse LLM response into structured variations."""
        try:
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                data = json.loads(response[start:end])
                variations = data.get("variations", [])
                if variations:
                    return variations
        except (json.JSONDecodeError, KeyError) as e:
            log.warning("Failed to parse variations: %s", e)

        # Fallback: return a single generic variation
        return [{
            "title": "Check this out",
            "caption": "Watch till the end!",
            "description": "Short-form content",
            "hashtags": ["#shorts", "#viral"],
            "hook_style": "generic",
        }]

    def _get_transcript(self, job: dict) -> str:
        """Extract transcript from job metadata."""
        try:
            metadata = json.loads(job.get("metadata", "{}"))
            return metadata.get("transcript", "")
        except (json.JSONDecodeError, TypeError):
            return ""

    def _get_insights_context(self) -> str:
        """Get recent insights from Bot 5 to inform writing."""
        insights = db.get_recent_insights(limit=5)
        if not insights:
            return "No performance insights available yet."

        lines = ["RECENT PERFORMANCE INSIGHTS:"]
        for insight in insights:
            lines.append(f"- [{insight['category']}] {insight['summary']}")
        return "\n".join(lines)
