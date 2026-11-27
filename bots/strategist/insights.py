"""
Trend analysis and pattern detection for Bot 5 (Nova).
Identifies what's working, what's not, and emerging opportunities.
"""

from __future__ import annotations

import json

from core.database import db
from core.model_manager import model_manager
from core.brand_profile import brand
from core.logger import get_logger

log = get_logger("nova")

INSIGHTS_PROMPT = """You are Nova, a data-driven content strategist.
Analyze the following performance data and generate actionable insights.

{brand_context}

PERFORMANCE DATA (last {period}):
{performance_data}

TOP PERFORMING VIDEOS:
{top_videos}

QUALITY TRENDS:
{quality_trends}

Generate insights in these categories:
1. HOOK PATTERNS: Which opening styles get the most engagement?
2. POSTING TIMES: When do videos perform best?
3. CONTENT TOPICS: What themes/topics are trending up or down?
4. AUDIENCE BEHAVIOR: What does the retention data tell us?
5. IMPROVEMENTS: What specific changes would boost performance?
6. GAPS: What content is the audience likely looking for that we haven't made?

Respond ONLY with valid JSON:
{{
    "insights": [
        {{
            "category": "<category>",
            "summary": "<1-2 sentence insight>",
            "confidence": <0.0-1.0>,
            "action": "<specific thing to do differently>",
            "priority": "<high|medium|low>"
        }}
    ]
}}
"""


def generate_insights(period: str = "30 days") -> list[dict]:
    """
    Run AI analysis on performance data to generate actionable insights.
    Uses Llama to find patterns humans might miss.
    """
    from bots.strategist.analytics import get_performance_summary, get_top_videos

    # Gather data
    days = int(period.split()[0]) if period.split()[0].isdigit() else 30
    performance = get_performance_summary(days=days)
    top_videos = get_top_videos(limit=10)
    quality_trends = _get_quality_trends()

    if not performance and not top_videos:
        log.info("Not enough data for insights generation")
        return []

    # Format data for prompt
    perf_text = json.dumps(performance, indent=2, default=str)
    top_text = "\n".join(
        f"- {v.get('title', 'Untitled')}: {v.get('views', 0)} views, "
        f"{v.get('likes', 0)} likes, avg duration {v.get('avg_view_duration', 0):.1f}s"
        for v in top_videos
    ) if top_videos else "No top video data yet."
    quality_text = json.dumps(quality_trends, indent=2, default=str)

    prompt = INSIGHTS_PROMPT.format(
        brand_context=brand.to_prompt_context(),
        period=period,
        performance_data=perf_text[:2000],
        top_videos=top_text[:1000],
        quality_trends=quality_text[:1000],
    )

    # Generate insights via Llama
    with model_manager.load_llama() as model_name:
        import ollama

        response = ollama.chat(
            model=model_name,
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.4},
        )

        raw = response["message"]["content"]

    insights = _parse_insights(raw)

    # Save to database
    saved = []
    for insight in insights:
        insight_id = db.save_insight(
            insight_type="ai_analysis",
            summary=insight["summary"],
            details=insight,
            category=insight.get("category", "general"),
            confidence=insight.get("confidence", 0.5),
        )
        insight["id"] = insight_id
        saved.append(insight)

    log.info("Generated %d insights for period: %s", len(saved), period)
    return saved


def _parse_insights(response: str) -> list[dict]:
    """Parse LLM response into structured insights."""
    try:
        start = response.find("{")
        end = response.rfind("}") + 1
        if start >= 0 and end > start:
            data = json.loads(response[start:end])
            return data.get("insights", [])
    except (json.JSONDecodeError, KeyError) as e:
        log.warning("Failed to parse insights: %s", e)

    return [{
        "category": "general",
        "summary": "Insufficient data for detailed analysis. Keep publishing to build data.",
        "confidence": 0.3,
        "action": "Continue publishing consistently",
        "priority": "medium",
    }]


def _get_quality_trends() -> dict:
    """Get quality score trends over time."""
    rows = db.conn.execute("""
        SELECT 
            DATE(created_at) as date,
            AVG(overall_score) as avg_score,
            AVG(hook_score) as avg_hook,
            AVG(pacing_score) as avg_pacing,
            AVG(audio_score) as avg_audio,
            COUNT(*) as reviews
        FROM quality_scores
        WHERE created_at >= datetime('now', '-30 days')
        GROUP BY date
        ORDER BY date DESC
        LIMIT 30
    """).fetchall()

    return {
        "daily_scores": [dict(r) for r in rows],
        "total_reviews": sum(dict(r)["reviews"] for r in rows) if rows else 0,
    }
