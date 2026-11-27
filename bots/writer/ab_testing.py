"""
A/B testing for content variations.
Generates multiple title/caption/hashtag options per video.
Tracks which variations perform best over time.
"""

from __future__ import annotations

import json
import random

from core.database import db
from core.logger import get_logger

log = get_logger("max")


def select_best_variation(job_id: int, platform: str) -> dict | None:
    """
    Select the best content variation for publishing.
    
    Strategy:
    - If we have performance data, use the highest-performing pattern.
    - Otherwise, randomly select to build data.
    """
    variations = db.get_content_variations(job_id, platform)
    if not variations:
        return None

    # Check if we have enough historical data for smart selection
    top_patterns = get_top_performing_patterns(platform, limit=5)

    if top_patterns:
        # Score each variation based on historical patterns
        scored = []
        for var in variations:
            score = _score_variation(var, top_patterns)
            scored.append((score, var))
        scored.sort(reverse=True, key=lambda x: x[0])
        selected = scored[0][1]
        log.info("Selected variation %d (pattern-matched score: %.2f)",
                 selected["variation_index"], scored[0][0])
    else:
        # Random selection to build initial data
        selected = random.choice(variations)
        log.info("Random selection (building data): variation %d",
                 selected["variation_index"])

    # Mark as selected
    db.select_variation(selected["id"])
    return selected


def get_top_performing_patterns(platform: str, limit: int = 5) -> list[dict]:
    """
    Analyze historical content performance to find winning patterns.
    Returns top-performing title/caption patterns with their metrics.
    """
    rows = db.conn.execute("""
        SELECT cm.title, cm.caption, cm.hashtags,
               AVG(ad.views) as avg_views,
               AVG(ad.likes) as avg_likes,
               AVG(ad.ctr) as avg_ctr,
               COUNT(ad.id) as data_points
        FROM content_metadata cm
        JOIN publish_records pr ON cm.job_id = pr.job_id AND cm.platform = pr.platform
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE cm.platform = ? AND cm.is_selected = 1 AND ad.views > 0
        GROUP BY cm.id
        HAVING data_points >= 1
        ORDER BY avg_views DESC
        LIMIT ?
    """, (platform, limit)).fetchall()

    return [dict(r) for r in rows]


def _score_variation(variation: dict, patterns: list[dict]) -> float:
    """Score a variation based on similarity to top-performing patterns."""
    if not patterns:
        return 0.0

    title = (variation.get("title") or "").lower()
    caption = (variation.get("caption") or "").lower()
    score = 0.0

    for pattern in patterns:
        p_title = (pattern.get("title") or "").lower()
        p_caption = (pattern.get("caption") or "").lower()

        # Simple keyword overlap scoring
        title_words = set(title.split())
        p_title_words = set(p_title.split())
        if title_words and p_title_words:
            overlap = len(title_words & p_title_words) / max(len(title_words), 1)
            score += overlap * pattern.get("avg_views", 0)

        # Caption style similarity (length similarity)
        len_ratio = min(len(caption), len(p_caption)) / max(len(caption), len(p_caption), 1)
        score += len_ratio * 0.1

    return score


def record_variation_performance(metadata_id: int, views: int, likes: int):
    """Update a variation's performance score for future selection."""
    score = views * 0.6 + likes * 0.4  # Weighted score
    db.conn.execute(
        "UPDATE content_metadata SET performance_score = ? WHERE id = ?",
        (score, metadata_id),
    )
    db.conn.commit()
