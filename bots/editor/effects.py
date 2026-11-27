"""
FFmpeg video effects: transitions, crop to 9:16, audio normalization, music mixing.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from core.config import settings
from core.brand_profile import brand
from core.logger import get_logger

log = get_logger("eddie")


def get_video_info(video_path: str) -> dict:
    """Probe video file for duration, resolution, codec info."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr}")
    return json.loads(result.stdout)


def get_duration(video_path: str) -> float:
    """Get video duration in seconds."""
    info = get_video_info(video_path)
    return float(info["format"].get("duration", 0))


def get_resolution(video_path: str) -> tuple[int, int]:
    """Get video width and height."""
    info = get_video_info(video_path)
    for stream in info.get("streams", []):
        if stream.get("codec_type") == "video":
            return stream["width"], stream["height"]
    return 0, 0


def crop_to_vertical(input_path: str, output_path: str) -> str:
    """
    Crop video to 9:16 aspect ratio (1080x1920) for short-form.
    Centers the crop on the original frame.
    """
    w, h = get_resolution(input_path)
    if w == 0 or h == 0:
        raise ValueError(f"Cannot detect resolution for {input_path}")

    target_w, target_h = 1080, 1920
    target_ratio = target_w / target_h  # 0.5625

    current_ratio = w / h
    if abs(current_ratio - target_ratio) < 0.01:
        # Already vertical, just scale
        vf = f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2"
    elif current_ratio > target_ratio:
        # Wider than 9:16 — crop width (landscape → portrait)
        crop_w = int(h * target_ratio)
        x_offset = (w - crop_w) // 2
        vf = f"crop={crop_w}:{h}:{x_offset}:0,scale={target_w}:{target_h}"
    else:
        # Taller than 9:16 — crop height
        crop_h = int(w / target_ratio)
        y_offset = (h - crop_h) // 2
        vf = f"crop={w}:{crop_h}:0:{y_offset},scale={target_w}:{target_h}"

    cmd = [
        "ffmpeg", "-y", "-i", str(input_path),
        "-vf", vf,
        "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
        "-c:a", "aac", "-b:a", "128k",
        str(output_path),
    ]
    _run_ffmpeg(cmd, "crop_to_vertical")
    return output_path


def normalize_audio(input_path: str, output_path: str,
                    target_db: float | None = None) -> str:
    """Normalize audio levels using EBU R128 loudness standard."""
    if target_db is None:
        target_db = brand.content_rules.get("audio_normalize_target_db", -16)

    # Two-pass loudnorm
    # Pass 1: measure
    cmd_measure = [
        "ffmpeg", "-y", "-i", str(input_path),
        "-af", f"loudnorm=I={target_db}:TP=-1.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ]
    result = subprocess.run(cmd_measure, capture_output=True, text=True, timeout=120)
    # Extract measured values from stderr
    stderr = result.stderr
    # Find the JSON block in ffmpeg output
    json_start = stderr.rfind("{")
    json_end = stderr.rfind("}") + 1
    if json_start >= 0 and json_end > json_start:
        measured = json.loads(stderr[json_start:json_end])
    else:
        # Fallback: single-pass normalization
        log.warning("Could not parse loudnorm measurement, using single-pass")
        cmd = [
            "ffmpeg", "-y", "-i", str(input_path),
            "-af", f"loudnorm=I={target_db}:TP=-1.5:LRA=11",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            str(output_path),
        ]
        _run_ffmpeg(cmd, "normalize_audio_single")
        return output_path

    # Pass 2: apply
    af = (
        f"loudnorm=I={target_db}:TP=-1.5:LRA=11:"
        f"measured_I={measured['input_i']}:"
        f"measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:"
        f"measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true"
    )
    cmd = [
        "ffmpeg", "-y", "-i", str(input_path),
        "-af", af,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
        str(output_path),
    ]
    _run_ffmpeg(cmd, "normalize_audio")
    return output_path


def mix_background_music(video_path: str, music_path: str, output_path: str,
                         music_volume: float | None = None) -> str:
    """Mix background music under the video's original audio."""
    if music_volume is None:
        music_volume = brand.content_rules.get("background_music_volume", 0.15)

    duration = get_duration(video_path)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-i", str(music_path),
        "-filter_complex",
        f"[1:a]aloop=loop=-1:size=2e+09,atrim=0:{duration},volume={music_volume}[music];"
        f"[0:a][music]amix=inputs=2:duration=first:dropout_transition=2[aout]",
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
        str(output_path),
    ]
    _run_ffmpeg(cmd, "mix_background_music")
    return output_path


def add_hook_text_overlay(input_path: str, output_path: str,
                          hook_text: str, duration: float = 3.0) -> str:
    """Add a text overlay in the first N seconds (the 'hook')."""
    # Escape special characters for FFmpeg drawtext
    safe_text = hook_text.replace("'", "\\'").replace(":", "\\:")

    vf = (
        f"drawtext=text='{safe_text}':"
        f"fontsize=48:fontcolor=white:borderw=3:bordercolor=black:"
        f"x=(w-text_w)/2:y=h*0.3:"
        f"enable='between(t,0.5,{duration})'"
    )

    cmd = [
        "ffmpeg", "-y", "-i", str(input_path),
        "-vf", vf,
        "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
        "-c:a", "copy",
        str(output_path),
    ]
    _run_ffmpeg(cmd, "hook_text_overlay")
    return output_path


def extract_audio(video_path: str, audio_path: str) -> str:
    """Extract audio track from video for processing (whisper, etc.)."""
    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
        str(audio_path),
    ]
    _run_ffmpeg(cmd, "extract_audio")
    return audio_path


def extract_frames(video_path: str, output_dir: str,
                   interval_sec: float = 5.0) -> list[str]:
    """Extract key frames at regular intervals for review (Bot 2)."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    output_pattern = str(Path(output_dir) / "frame_%04d.jpg")

    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vf", f"fps=1/{interval_sec}",
        "-q:v", "2",
        output_pattern,
    ]
    _run_ffmpeg(cmd, "extract_frames")

    frames = sorted(Path(output_dir).glob("frame_*.jpg"))
    return [str(f) for f in frames]


def _run_ffmpeg(cmd: list[str], operation: str):
    """Run an FFmpeg command with error handling."""
    log.debug("FFmpeg [%s]: %s", operation, " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        log.error("FFmpeg [%s] failed: %s", operation, result.stderr[-500:])
        raise RuntimeError(f"FFmpeg {operation} failed: {result.stderr[-200:]}")
    log.debug("FFmpeg [%s] completed", operation)
