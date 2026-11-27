"""
Quality scoring system for Bot 2 (Quinn).
Scores 1-10 on: hook strength, pacing, audio quality, subtitle accuracy, visual clarity.
"""

from __future__ import annotations

import json
from core.model_manager import model_manager
from core.brand_profile import brand
from core.logger import get_logger

log = get_logger("quinn")

REVIEW_PROMPT = """You are Quinn, an expert short-form video quality reviewer.
You must score this video on 5 criteria, each from 1-10.

{brand_context}

VIDEO INFO:
- Duration: {duration}s
- Resolution: {resolution}
- Transcript: {transcript}

SCORING CRITERIA:
1. HOOK (1-10): Does the first 3 seconds grab attention? Is there a compelling opening?
2. PACING (1-10): Is the content well-timed? No dead air? Good rhythm?
3. AUDIO (1-10): Is audio clear, normalized, no clipping/distortion?
4. SUBTITLE (1-10): Are subtitles accurate, readable, well-timed?
5. VISUAL (1-10): Is framing good? 9:16 ratio correct? Good lighting/clarity?

RULES:
- Be strict but fair. A 7 means "good enough to publish."
- Score below 7 means the video needs fixes before publishing.
- Provide specific, actionable feedback for any score below 7.

Respond ONLY with valid JSON in this exact format:
{{
    "hook": <score>,
    "pacing": <score>,
    "audio": <score>,
    "subtitle": <score>,
    "visual": <score>,
    "overall": <average>,
    "passed": <true/false>,
    "feedback": "<specific notes on what needs improvement>",
    "strengths": "<what's working well>"
}}
"""


def score_video(
    duration: float,
    resolution: str,
    transcript: str,
    frame_analysis: str = "",
) -> dict:
    """
    Score a video using Ollama (Llama 3.1 8B).
    Returns scores dict + pass/fail + feedback.
    """
    prompt = REVIEW_PROMPT.format(
        brand_context=brand.to_prompt_context(),
        duration=f"{duration:.1f}",
        resolution=resolution,
        transcript=transcript[:2000],  # Truncate for context window
    )

    if frame_analysis:
        prompt += f"\n\nFRAME ANALYSIS (from visual AI):\n{frame_analysis}"

    with model_manager.load_llama() as model_name:
        import ollama
        log.info("Scoring video with %s", model_name)

        response = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.3},  # Low temp for consistent scoring
        )

        raw_response = response["message"]["content"]
        log.debug("Raw scoring response: %s", raw_response[:500])

    return _parse_scores(raw_response)


def _parse_scores(response: str) -> dict:
    """Parse LLM response into structured scores."""
    # Try to extract JSON from the response
    try:
        # Find JSON block in response
        start = response.find("{")
        end = response.rfind("}") + 1
        if start >= 0 and end > start:
            data = json.loads(response[start:end])
        else:
            raise ValueError("No JSON found in response")
    except (json.JSONDecodeError, ValueError) as e:
        log.warning("Failed to parse scores: %s — using defaults", e)
        return _default_scores("Could not parse AI review response")

    # Validate and clamp scores
    scores = {}
    for key in ("hook", "pacing", "audio", "subtitle", "visual"):
        val = data.get(key, 5)
        scores[key] = max(1, min(10, int(val))) if isinstance(val, (int, float)) else 5

    # Calculate overall as average
    scores["overall"] = round(sum(scores.values()) / len(scores), 1)
    scores["passed"] = data.get("passed", scores["overall"] >= 7)
    scores["feedback"] = data.get("feedback", "")
    scores["strengths"] = data.get("strengths", "")

    return scores


def _default_scores(reason: str) -> dict:
    return {
        "hook": 5, "pacing": 5, "audio": 5, "subtitle": 5, "visual": 5,
        "overall": 5.0, "passed": False,
        "feedback": f"Auto-scored due to: {reason}",
        "strengths": "",
    }


def check_banned_words(transcript: str) -> list[str]:
    """Check transcript for banned words from brand profile."""
    found = []
    lower_transcript = transcript.lower()
    for word in brand.banned_words:
        if word.lower() in lower_transcript:
            found.append(word)
    return found
