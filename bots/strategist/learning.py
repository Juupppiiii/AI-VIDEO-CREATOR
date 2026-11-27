"""
Learning loop — feeds Bot 5 insights back to Bots 1, 3, and 4.
The core feedback mechanism that makes the system smarter over time.
"""

from __future__ import annotations

import json
from datetime import datetime

from core.database import db
from core.logger import get_logger

log = get_logger("nova")


def get_editor_guidance() -> dict:
    """
    Generate guidance for Bot 1 (Eddie) based on analytics.
    Tells the editor what visual patterns work best.
    """
    guidance = {
        "hook_duration": 3.0,
        "subtitle_style": "default",
        "pacing_notes": "",
        "visual_notes": "",
    }

    # Analyze quality scores vs performance
    rows = db.conn.execute("""
        SELECT 
            qs.hook_score, qs.pacing_score, qs.visual_score,
            AVG(ad.views) as avg_views
        FROM quality_scores qs
        JOIN jobs j ON qs.job_id = j.id
        JOIN publish_records pr ON j.id = pr.job_id
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE qs.passed = 1
        GROUP BY qs.id
        ORDER BY avg_views DESC
        LIMIT 20
    """).fetchall()

    if len(rows) >= 5:
        top_half = rows[: len(rows) // 2]
        bottom_half = rows[len(rows) // 2 :]

        avg_top_hook = sum(r[0] for r in top_half) / len(top_half)
        avg_bottom_hook = sum(r[0] for r in bottom_half) / len(bottom_half)

        if avg_top_hook > avg_bottom_hook + 1:
            guidance["pacing_notes"] = (
                "Higher hook scores correlate with better performance. "
                "Focus on strong first 3 seconds."
            )

        avg_top_visual = sum(r[2] for r in top_half) / len(top_half)
        if avg_top_visual >= 8:
            guidance["visual_notes"] = "Top videos have high visual clarity scores (8+). Maintain quality."

    return guidance


def get_writer_guidance() -> dict:
    """
    Generate guidance for Bot 3 (Max) based on analytics.
    Tells the writer what title/caption patterns perform best.
    """
    guidance = {
        "top_title_patterns": [],
        "top_hashtags": [],
        "caption_length_sweet_spot": "",
        "avoid_patterns": [],
    }

    # Analyze title patterns of top performers
    rows = db.conn.execute("""
        SELECT cm.title, cm.caption, cm.hashtags,
               ad.views, ad.likes
        FROM content_metadata cm
        JOIN publish_records pr ON cm.job_id = pr.job_id AND cm.platform = pr.platform
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE cm.is_selected = 1
        ORDER BY ad.views DESC
        LIMIT 20
    """).fetchall()

    if rows:
        # Title length analysis
        top_titles = [dict(r) for r in rows[:10]]
        avg_title_len = sum(len(t["title"]) for t in top_titles) / len(top_titles)
        guidance["caption_length_sweet_spot"] = (
            f"Top titles average {avg_title_len:.0f} characters"
        )

        # Extract winning hashtag patterns
        all_tags = []
        for r in rows[:10]:
            try:
                tags = json.loads(dict(r).get("hashtags", "[]"))
                all_tags.extend(tags)
            except (json.JSONDecodeError, TypeError):
                pass

        if all_tags:
            from collections import Counter
            tag_counts = Counter(all_tags).most_common(10)
            guidance["top_hashtags"] = [tag for tag, _ in tag_counts]

    return guidance


def get_publisher_guidance() -> dict:
    """
    Generate guidance for Bot 4 (Dash) based on analytics.
    Optimal posting times and platform preferences.
    """
    guidance = {
        "best_hours_by_platform": {},
        "platform_performance": {},
    }

    # Best posting hours
    rows = db.conn.execute("""
        SELECT pr.platform,
               CAST(strftime('%H', pr.published_at) AS INTEGER) as hour,
               AVG(ad.views) as avg_views
        FROM publish_records pr
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE pr.status = 'published'
        GROUP BY pr.platform, hour
        ORDER BY pr.platform, avg_views DESC
    """).fetchall()

    platform_hours = {}
    for row in rows:
        data = dict(row)
        platform = data["platform"]
        if platform not in platform_hours:
            platform_hours[platform] = []
        if len(platform_hours[platform]) < 4:
            platform_hours[platform].append(data["hour"])

    guidance["best_hours_by_platform"] = platform_hours

    # Platform comparison
    rows = db.conn.execute("""
        SELECT pr.platform,
               AVG(ad.views) as avg_views,
               AVG(ad.likes) as avg_likes,
               COUNT(*) as video_count
        FROM publish_records pr
        JOIN analytics_data ad ON pr.id = ad.publish_record_id
        WHERE pr.status = 'published'
        GROUP BY pr.platform
    """).fetchall()

    for row in rows:
        data = dict(row)
        guidance["platform_performance"][data["platform"]] = {
            "avg_views": data["avg_views"],
            "avg_likes": data["avg_likes"],
            "video_count": data["video_count"],
        }

    return guidance


def compile_all_guidance() -> dict:
    """Compile all guidance into a single report for all bots."""
    return {
        "generated_at": datetime.now().isoformat(),
        "editor": get_editor_guidance(),
        "writer": get_writer_guidance(),
        "publisher": get_publisher_guidance(),
    }
