"""
Video templates: intro/outro overlays, text style presets.
Generates FFmpeg filter graphs for consistent branding.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from core.brand_profile import brand
from core.config import settings
from core.logger import get_logger

log = get_logger("eddie")

TEMPLATES_DIR = settings.pipeline.templates_dir


def apply_intro(video_path: str, output_path: str,
                intro_path: str | None = None) -> str:
    """
    Prepend intro clip to video.
    If no intro file exists, adds a branded fade-in.
    """
    if intro_path and Path(intro_path).exists():
        # Concat intro + video
        concat_list = Path(output_path).with_suffix(".txt")
        concat_list.write_text(
            f"file '{intro_path}'\nfile '{video_path}'\n",
            encoding="utf-8",
        )
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
            "-c:a", "aac", "-b:a", "128k",
            str(output_path),
        ]
        _run(cmd, "apply_intro_clip")
        concat_list.unlink(missing_ok=True)
    else:
        # Simple branded fade-in
        intro_sec = brand.visual_style.get("intro_duration_sec", 1.5)
        cmd = [
            "ffmpeg", "-y", "-i", str(video_path),
            "-vf", f"fade=t=in:st=0:d={intro_sec}",
            "-af", f"afade=t=in:st=0:d={intro_sec}",
            "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
            "-c:a", "aac", "-b:a", "128k",
            str(output_path),
        ]
        _run(cmd, "apply_intro_fade")

    log.info("Intro applied: %s", output_path)
    return output_path


def apply_outro(video_path: str, output_path: str,
                outro_path: str | None = None) -> str:
    """
    Append outro clip or add branded fade-out to video.
    """
    from bots.editor.effects import get_duration

    if outro_path and Path(outro_path).exists():
        concat_list = Path(output_path).with_suffix(".txt")
        concat_list.write_text(
            f"file '{video_path}'\nfile '{outro_path}'\n",
            encoding="utf-8",
        )
        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
            "-c:a", "aac", "-b:a", "128k",
            str(output_path),
        ]
        _run(cmd, "apply_outro_clip")
        concat_list.unlink(missing_ok=True)
    else:
        duration = get_duration(video_path)
        outro_sec = brand.visual_style.get("outro_duration_sec", 2.0)
        fade_start = max(0, duration - outro_sec)
        cmd = [
            "ffmpeg", "-y", "-i", str(video_path),
            "-vf", f"fade=t=out:st={fade_start}:d={outro_sec}",
            "-af", f"afade=t=out:st={fade_start}:d={outro_sec}",
            "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
            "-c:a", "aac", "-b:a", "128k",
            str(output_path),
        ]
        _run(cmd, "apply_outro_fade")

    log.info("Outro applied: %s", output_path)
    return output_path


def get_available_templates() -> dict:
    """List available intro/outro templates."""
    templates = {"intros": [], "outros": [], "music": []}
    if TEMPLATES_DIR.exists():
        for f in TEMPLATES_DIR.iterdir():
            name = f.stem.lower()
            if f.suffix in (".mp4", ".mov", ".webm"):
                if "intro" in name:
                    templates["intros"].append(str(f))
                elif "outro" in name:
                    templates["outros"].append(str(f))
            elif f.suffix in (".mp3", ".wav", ".ogg"):
                templates["music"].append(str(f))
    return templates


def _run(cmd: list[str], operation: str):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg {operation} failed: {result.stderr[-200:]}")
