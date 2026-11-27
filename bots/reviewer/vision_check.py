"""
LLaVA-based visual frame analysis for Bot 2 (Quinn).
Analyzes key frames for visual quality, framing, and brand consistency.
"""

from __future__ import annotations

import base64
from pathlib import Path

from core.model_manager import model_manager
from core.brand_profile import brand
from core.logger import get_logger

log = get_logger("quinn")

VISION_PROMPT = """Analyze this video frame for quality. Rate and comment on:
1. Visual clarity (is it sharp, well-lit, not blurry?)
2. Framing (is the subject well-positioned for vertical 9:16 format?)
3. Text readability (if there are subtitles/overlays, are they readable?)
4. Overall visual appeal (would this stop someone from scrolling?)

Be concise. Focus on issues that would hurt viewer retention.
Respond in 3-5 sentences max."""


def analyze_frames(frame_paths: list[str], max_frames: int = 3) -> str:
    """
    Analyze key frames using LLaVA vision model.
    Returns combined analysis text.
    
    Loads LLaVA into GPU, analyzes frames, then unloads.
    """
    if not frame_paths:
        return "No frames available for analysis."

    # Analyze a sample of frames (first, middle, last)
    selected = _select_key_frames(frame_paths, max_frames)
    analyses = []

    with model_manager.load_llava() as model_name:
        import ollama

        for i, frame_path in enumerate(selected):
            log.info("Analyzing frame %d/%d: %s", i + 1, len(selected), frame_path)

            try:
                # Read and encode frame
                image_data = Path(frame_path).read_bytes()
                b64_image = base64.b64encode(image_data).decode("utf-8")

                position = _frame_position_label(i, len(selected))

                response = ollama.chat(
                    model=model_name,
                    messages=[{
                        "role": "user",
                        "content": f"[Frame {i+1} — {position}] {VISION_PROMPT}",
                        "images": [b64_image],
                    }],
                    options={"temperature": 0.3},
                )

                analysis = response["message"]["content"]
                analyses.append(f"Frame {i+1} ({position}): {analysis}")
                log.debug("Frame %d analysis: %s", i + 1, analysis[:200])

            except Exception as e:
                log.warning("Frame analysis failed for %s: %s", frame_path, e)
                analyses.append(f"Frame {i+1}: Analysis failed — {e}")

    combined = "\n\n".join(analyses)
    log.info("Visual analysis complete: %d frames analyzed", len(analyses))
    return combined


def _select_key_frames(frame_paths: list[str], max_frames: int) -> list[str]:
    """Select first, middle, and last frames for analysis."""
    if len(frame_paths) <= max_frames:
        return frame_paths

    indices = [0]  # Always include first frame (the hook)
    if max_frames >= 2:
        indices.append(len(frame_paths) // 2)  # Middle
    if max_frames >= 3:
        indices.append(len(frame_paths) - 1)  # Last

    return [frame_paths[i] for i in indices[:max_frames]]


def _frame_position_label(index: int, total: int) -> str:
    if index == 0:
        return "opening/hook"
    elif index == total - 1:
        return "ending"
    else:
        return "middle"
