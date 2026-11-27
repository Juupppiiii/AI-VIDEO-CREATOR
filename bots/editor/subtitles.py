"""
Subtitle generation using faster-whisper with word-level timestamps.
Outputs ASS/SSA format for animated caption burning via FFmpeg.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from core.model_manager import model_manager
from core.brand_profile import brand
from core.logger import get_logger

log = get_logger("eddie")


class SubtitleSegment(NamedTuple):
    """A single subtitle line with timing."""
    index: int
    start: float
    end: float
    text: str


def transcribe_video(audio_path: str, language: str = "en") -> list[SubtitleSegment]:
    """
    Transcribe audio using faster-whisper.
    Returns word-level subtitle segments.
    Loads whisper into GPU, transcribes, then unloads.
    """
    segments_out = []

    with model_manager.load_whisper(model_size="base", device="cuda", compute_type="float16") as whisper:
        log.info("Transcribing audio: %s", audio_path)
        segments, info = whisper.transcribe(
            audio_path,
            language=language,
            word_timestamps=True,
            vad_filter=True,
        )
        log.info("Detected language: %s (probability %.2f)", info.language, info.language_probability)

        idx = 0
        for segment in segments:
            if segment.words:
                # Group words into display-friendly chunks (max ~6 words per line)
                word_groups = _group_words(segment.words, max_words=6, max_duration=3.0)
                for group_start, group_end, group_text in word_groups:
                    idx += 1
                    segments_out.append(SubtitleSegment(
                        index=idx,
                        start=group_start,
                        end=group_end,
                        text=group_text.strip(),
                    ))
            else:
                idx += 1
                segments_out.append(SubtitleSegment(
                    index=idx,
                    start=segment.start,
                    end=segment.end,
                    text=segment.text.strip(),
                ))

    log.info("Transcription complete: %d subtitle segments", len(segments_out))
    return segments_out


def _group_words(words, max_words: int = 6, max_duration: float = 3.0) -> list[tuple[float, float, str]]:
    """Group words into subtitle-friendly chunks."""
    groups = []
    current_words = []
    group_start = None

    for word in words:
        if group_start is None:
            group_start = word.start

        current_words.append(word.word)
        group_end = word.end

        # Break on: max words, max duration, or sentence-ending punctuation
        should_break = (
            len(current_words) >= max_words
            or (group_end - group_start) >= max_duration
            or word.word.rstrip().endswith((".", "!", "?", ","))
        )

        if should_break:
            text = " ".join(current_words)
            groups.append((group_start, group_end, text))
            current_words = []
            group_start = None

    # Remaining words
    if current_words and group_start is not None:
        groups.append((group_start, group_end, " ".join(current_words)))

    return groups


def generate_srt(segments: list[SubtitleSegment], output_path: str) -> str:
    """Generate SRT subtitle file."""
    lines = []
    for seg in segments:
        lines.append(str(seg.index))
        lines.append(f"{_format_time_srt(seg.start)} --> {_format_time_srt(seg.end)}")
        lines.append(seg.text)
        lines.append("")

    Path(output_path).write_text("\n".join(lines), encoding="utf-8")
    log.info("SRT file saved: %s", output_path)
    return output_path


def generate_ass(segments: list[SubtitleSegment], output_path: str) -> str:
    """
    Generate ASS/SSA subtitle file with animated styling.
    Uses brand profile for font, color, and position settings.
    """
    style = brand.visual_style
    font = style.get("subtitle_font", "Montserrat-Bold")
    color = _hex_to_ass_color(style.get("subtitle_color", "#FFFFFF"))
    outline_color = _hex_to_ass_color(style.get("subtitle_outline", "#000000"))
    position = style.get("subtitle_position", "center")

    # ASS alignment: 2=bottom-center, 5=center, 8=top-center
    alignment = {"bottom": 2, "center": 5, "top": 8}.get(position, 5)

    header = f"""[Script Info]
Title: AI Content Crew Subtitles
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},52,{color},&H000000FF,{outline_color},&H80000000,-1,0,0,0,100,100,0,0,1,3,1,{alignment},40,40,80,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []
    for seg in segments:
        start = _format_time_ass(seg.start)
        end = _format_time_ass(seg.end)
        # Add pop-in animation effect
        text = r"{\fad(150,100)}" + seg.text
        events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}")

    content = header + "\n".join(events) + "\n"
    Path(output_path).write_text(content, encoding="utf-8")
    log.info("ASS subtitle file saved: %s", output_path)
    return output_path


def burn_subtitles(video_path: str, subtitle_path: str, output_path: str) -> str:
    """Burn ASS/SSA subtitles into video using FFmpeg."""
    import subprocess

    # Escape path for FFmpeg filter (Windows backslashes)
    safe_sub_path = str(subtitle_path).replace("\\", "/").replace(":", "\\:")

    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vf", f"ass='{safe_sub_path}'",
        "-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23",
        "-c:a", "copy",
        str(output_path),
    ]

    log.info("Burning subtitles into video")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        log.error("Subtitle burn failed: %s", result.stderr[-500:])
        raise RuntimeError(f"Subtitle burn failed: {result.stderr[-200:]}")

    log.info("Subtitles burned: %s", output_path)
    return output_path


def get_transcript_text(segments: list[SubtitleSegment]) -> str:
    """Get plain text transcript from subtitle segments."""
    return " ".join(seg.text for seg in segments)


def _format_time_srt(seconds: float) -> str:
    """Format seconds to SRT timestamp: HH:MM:SS,mmm"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _format_time_ass(seconds: float) -> str:
    """Format seconds to ASS timestamp: H:MM:SS.cc"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    cs = int((seconds % 1) * 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _hex_to_ass_color(hex_color: str) -> str:
    """Convert #RRGGBB to ASS color format &H00BBGGRR."""
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return f"&H00{b:02X}{g:02X}{r:02X}"
