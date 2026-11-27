"""
Bot 1 "Eddie" — Video Editor
Main orchestrator for the editing pipeline:
  1. Crop to 9:16
  2. Normalize audio
  3. Generate subtitles (faster-whisper)
  4. Burn animated captions (ASS via FFmpeg)
  5. Apply intro/outro
  6. Optional: hook text overlay, background music
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from core.config import settings
from core.database import db, JobStatus
from core.brand_profile import brand
from core.logger import get_logger, log_job_event, log_error

from bots.editor.effects import (
    crop_to_vertical, normalize_audio, mix_background_music,
    add_hook_text_overlay, extract_audio, get_duration, get_resolution,
)
from bots.editor.subtitles import (
    transcribe_video, generate_ass, burn_subtitles, get_transcript_text,
)
from bots.editor.templates import apply_intro, apply_outro, get_available_templates

log = get_logger("eddie")

BOT_NAME = "eddie"


class EditorBot:
    """
    Bot 1 — Eddie: Processes raw video into short-form ready content.
    
    Pipeline per job:
      raw.mp4 → cropped → audio-normalized → subtitled → intro/outro → output
    """

    def __init__(self):
        self.name = BOT_NAME
        self.work_dir = settings.pipeline.output_dir / "_eddie_work"
        self.work_dir.mkdir(parents=True, exist_ok=True)

    def process(self, job_id: int) -> dict:
        """
        Full editing pipeline for a single job.
        Returns dict with output_file, transcript, and processing metadata.
        """
        start_time = time.time()
        timing_id = db.start_timing(job_id, self.name)
        db.update_bot_status(self.name, "working", job_id)
        db.update_job_status(job_id, JobStatus.EDITING, self.name, "Starting edit")

        job = db.get_job(job_id)
        source = Path(job["source_file"])
        log_job_event(self.name, job_id, "EDIT_START", str(source))

        try:
            # Create working directory for this job
            job_work = self.work_dir / f"job_{job_id}"
            job_work.mkdir(parents=True, exist_ok=True)

            result = self._run_pipeline(job_id, source, job_work)

            # Move final output to output directory
            final_name = f"{source.stem}_edited.mp4"
            final_path = settings.pipeline.output_dir / final_name
            shutil.move(str(result["output_file"]), str(final_path))
            result["output_file"] = str(final_path)

            # Update job
            duration = time.time() - start_time
            db.update_job_status(
                job_id, JobStatus.REVIEWING, self.name,
                f"Edit complete in {duration:.1f}s",
                output_file=str(final_path),
            )
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "idle")
            db.increment_bot_stats(self.name, True, duration)

            log_job_event(self.name, job_id, "EDIT_COMPLETE",
                         f"{duration:.1f}s — {final_path}")

            # Cleanup work directory
            shutil.rmtree(job_work, ignore_errors=True)

            return result

        except Exception as e:
            db.stop_timing(timing_id)
            db.update_bot_status(self.name, "failed", job_id)
            db.increment_bot_stats(self.name, False, time.time() - start_time)
            log_error(self.name, e, f"Job #{job_id} editing failed")
            raise

    def _run_pipeline(self, job_id: int, source: Path, work_dir: Path) -> dict:
        """Execute the editing pipeline step by step."""
        metadata = {"steps_completed": [], "transcript": ""}

        # Step 1: Crop to 9:16 vertical
        log_job_event(self.name, job_id, "STEP", "Cropping to 9:16")
        cropped = str(work_dir / "01_cropped.mp4")
        crop_to_vertical(str(source), cropped)
        metadata["steps_completed"].append("crop_9x16")
        current = cropped

        # Step 2: Normalize audio
        log_job_event(self.name, job_id, "STEP", "Normalizing audio")
        normalized = str(work_dir / "02_normalized.mp4")
        normalize_audio(current, normalized)
        metadata["steps_completed"].append("audio_normalize")
        current = normalized

        # Step 3: Extract audio for transcription
        log_job_event(self.name, job_id, "STEP", "Extracting audio for transcription")
        audio_wav = str(work_dir / "audio.wav")
        extract_audio(current, audio_wav)

        # Step 4: Generate subtitles via faster-whisper
        log_job_event(self.name, job_id, "STEP", "Generating subtitles (faster-whisper)")
        segments = transcribe_video(audio_wav)
        metadata["transcript"] = get_transcript_text(segments)
        metadata["subtitle_count"] = len(segments)

        # Generate ASS subtitle file
        ass_path = str(work_dir / "subtitles.ass")
        generate_ass(segments, ass_path)
        metadata["steps_completed"].append("subtitles")

        # Step 5: Burn subtitles into video
        log_job_event(self.name, job_id, "STEP", "Burning subtitles")
        subtitled = str(work_dir / "03_subtitled.mp4")
        burn_subtitles(current, ass_path, subtitled)
        metadata["steps_completed"].append("burn_subtitles")
        current = subtitled

        # Step 6: Apply intro/outro (fade if no template files)
        log_job_event(self.name, job_id, "STEP", "Applying intro/outro")
        templates = get_available_templates()
        intro_file = templates["intros"][0] if templates["intros"] else None
        outro_file = templates["outros"][0] if templates["outros"] else None

        with_intro = str(work_dir / "04_intro.mp4")
        apply_intro(current, with_intro, intro_file)
        current = with_intro

        final = str(work_dir / "05_final.mp4")
        apply_outro(current, final, outro_file)
        metadata["steps_completed"].append("intro_outro")
        current = final

        # Step 7: Optional background music
        if templates["music"]:
            log_job_event(self.name, job_id, "STEP", "Mixing background music")
            with_music = str(work_dir / "06_music.mp4")
            mix_background_music(current, templates["music"][0], with_music)
            metadata["steps_completed"].append("background_music")
            current = with_music

        # Gather final video info
        metadata["duration_sec"] = get_duration(current)
        w, h = get_resolution(current)
        metadata["resolution"] = f"{w}x{h}"

        return {
            "output_file": current,
            "transcript": metadata["transcript"],
            "metadata": metadata,
        }

    def reprocess_with_notes(self, job_id: int, rejection_notes: str) -> dict:
        """
        Re-edit a video based on Bot 2's rejection feedback.
        Currently re-runs the full pipeline — future: targeted fixes.
        """
        log_job_event(self.name, job_id, "RE-EDIT", f"Notes: {rejection_notes}")
        job = db.get_job(job_id)
        return self.process(job_id)
