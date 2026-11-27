"""
SQLite database for AI Content Crew.
Tracks jobs, quality scores, analytics, bot status, and reports.
"""

from __future__ import annotations

import sqlite3
import json
from datetime import datetime
from pathlib import Path
from enum import Enum
from typing import Any, Optional
from core.config import settings
from core.logger import get_logger

log = get_logger("database")


class JobStatus(str, Enum):
    QUEUED = "queued"
    EDITING = "editing"
    REVIEWING = "reviewing"
    REJECTED = "rejected"
    WRITING = "writing"
    AWAITING_APPROVAL = "awaiting_approval"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    TRACKING = "tracking"
    COMPLETED = "completed"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


class BotState(str, Enum):
    IDLE = "idle"
    WORKING = "working"
    FAILED = "failed"
    STUCK = "stuck"


SCHEMA_SQL = """
-- Pipeline jobs (the central work queue)
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    output_file TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    current_bot TEXT,
    retry_count INTEGER DEFAULT 0,
    max_retries INTEGER DEFAULT 3,
    rejection_notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    metadata TEXT DEFAULT '{}'
);

-- Job status change log
CREATE TABLE IF NOT EXISTS job_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    bot_name TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    message TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

-- Bot 2 quality review scores
CREATE TABLE IF NOT EXISTS quality_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    review_round INTEGER DEFAULT 1,
    hook_score REAL,
    pacing_score REAL,
    audio_score REAL,
    subtitle_score REAL,
    visual_score REAL,
    overall_score REAL,
    passed INTEGER DEFAULT 0,
    notes TEXT,
    frame_analysis TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

-- Bot 3 generated content metadata
CREATE TABLE IF NOT EXISTS content_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    variation_index INTEGER DEFAULT 0,
    title TEXT,
    caption TEXT,
    description TEXT,
    hashtags TEXT,
    is_selected INTEGER DEFAULT 0,
    performance_score REAL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

-- Bot 4 publish records
CREATE TABLE IF NOT EXISTS publish_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    platform_video_id TEXT,
    publish_url TEXT,
    status TEXT DEFAULT 'pending',
    published_at TEXT,
    error_message TEXT,
    metadata_id INTEGER,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id),
    FOREIGN KEY (metadata_id) REFERENCES content_metadata(id)
);

-- Bot 5 analytics snapshots
CREATE TABLE IF NOT EXISTS analytics_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    publish_record_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    views INTEGER DEFAULT 0,
    likes INTEGER DEFAULT 0,
    comments INTEGER DEFAULT 0,
    shares INTEGER DEFAULT 0,
    watch_time_seconds REAL DEFAULT 0,
    avg_view_duration REAL DEFAULT 0,
    retention_rate REAL DEFAULT 0,
    ctr REAL DEFAULT 0,
    snapshot_at TEXT NOT NULL,
    raw_data TEXT DEFAULT '{}',
    FOREIGN KEY (publish_record_id) REFERENCES publish_records(id)
);

-- Bot 5 insights
CREATE TABLE IF NOT EXISTS insights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    insight_type TEXT NOT NULL,
    category TEXT,
    summary TEXT NOT NULL,
    details TEXT DEFAULT '{}',
    confidence REAL DEFAULT 0.5,
    actionable INTEGER DEFAULT 1,
    created_at TEXT NOT NULL
);

-- Bot 5 content calendar
CREATE TABLE IF NOT EXISTS content_calendar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    planned_date TEXT NOT NULL,
    topic TEXT,
    content_type TEXT,
    platform TEXT,
    status TEXT DEFAULT 'planned',
    job_id INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

-- Bot 6 bot status tracking
CREATE TABLE IF NOT EXISTS bot_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bot_name TEXT NOT NULL UNIQUE,
    display_name TEXT,
    state TEXT DEFAULT 'idle',
    current_job_id INTEGER,
    last_active TEXT,
    total_jobs_processed INTEGER DEFAULT 0,
    total_errors INTEGER DEFAULT 0,
    avg_processing_time_sec REAL DEFAULT 0,
    metadata TEXT DEFAULT '{}'
);

-- Bot 6 reports
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type TEXT NOT NULL,
    period_start TEXT,
    period_end TEXT,
    summary TEXT,
    data TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

-- Pipeline timing
CREATE TABLE IF NOT EXISTS pipeline_timing (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER NOT NULL,
    bot_name TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_sec REAL,
    FOREIGN KEY (job_id) REFERENCES jobs(id)
);

-- Initialize default bot status rows
INSERT OR IGNORE INTO bot_status (bot_name, display_name, state) VALUES
    ('eddie', 'Bot 1 — Eddie (Editor)', 'idle'),
    ('quinn', 'Bot 2 — Quinn (Reviewer)', 'idle'),
    ('max', 'Bot 3 — Max (Writer)', 'idle'),
    ('dash', 'Bot 4 — Dash (Publisher)', 'idle'),
    ('nova', 'Bot 5 — Nova (Strategist)', 'idle'),
    ('chief', 'Bot 6 — Chief (Manager)', 'idle');
"""


class Database:
    """SQLite database manager for the crew pipeline."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or settings.pipeline.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
        return self._conn

    def initialize(self):
        """Create all tables if they don't exist."""
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()
        log.info("Database initialized at %s", self.db_path)

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    # ── Job Operations ──────────────────────────────────────────

    def create_job(self, source_file: str, metadata: dict | None = None) -> int:
        """Create a new pipeline job. Returns the job ID."""
        now = _now()
        cur = self.conn.execute(
            "INSERT INTO jobs (source_file, status, created_at, updated_at, metadata) VALUES (?, ?, ?, ?, ?)",
            (source_file, JobStatus.QUEUED, now, now, json.dumps(metadata or {})),
        )
        self.conn.commit()
        job_id = cur.lastrowid
        log.info("Created job #%d for %s", job_id, source_file)
        return job_id

    def get_job(self, job_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def get_jobs_by_status(self, status: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY created_at ASC", (status,)
        ).fetchall()
        return [dict(r) for r in rows]

    def update_job_status(
        self, job_id: int, status: str, bot_name: str = "", message: str = "",
        output_file: str | None = None, rejection_notes: str | None = None,
    ):
        """Update job status and log the transition."""
        job = self.get_job(job_id)
        if not job:
            return

        now = _now()
        updates = {"status": status, "updated_at": now, "current_bot": bot_name or job["current_bot"]}
        if output_file:
            updates["output_file"] = output_file
        if rejection_notes is not None:
            updates["rejection_notes"] = rejection_notes
        if status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD_LETTER):
            updates["completed_at"] = now

        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [job_id]
        self.conn.execute(f"UPDATE jobs SET {set_clause} WHERE id = ?", values)

        # Log the transition
        self.conn.execute(
            "INSERT INTO job_logs (job_id, bot_name, from_status, to_status, message, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, bot_name, job["status"], status, message, now),
        )
        self.conn.commit()

    def increment_retry(self, job_id: int) -> int:
        """Increment retry count, return new count."""
        self.conn.execute("UPDATE jobs SET retry_count = retry_count + 1 WHERE id = ?", (job_id,))
        self.conn.commit()
        job = self.get_job(job_id)
        return job["retry_count"] if job else 0

    def get_next_queued_job(self) -> dict | None:
        """Get the oldest queued job."""
        row = self.conn.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY created_at ASC LIMIT 1",
            (JobStatus.QUEUED,),
        ).fetchone()
        return dict(row) if row else None

    def get_all_active_jobs(self) -> list[dict]:
        """Get all jobs that aren't completed/failed/dead."""
        rows = self.conn.execute(
            "SELECT * FROM jobs WHERE status NOT IN (?, ?, ?) ORDER BY created_at ASC",
            (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD_LETTER),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Quality Scores ──────────────────────────────────────────

    def save_quality_score(
        self, job_id: int, scores: dict, passed: bool, notes: str = "",
        frame_analysis: str = "", review_round: int = 1,
    ) -> int:
        cur = self.conn.execute(
            """INSERT INTO quality_scores
               (job_id, review_round, hook_score, pacing_score, audio_score,
                subtitle_score, visual_score, overall_score, passed, notes,
                frame_analysis, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                job_id, review_round,
                scores.get("hook", 0), scores.get("pacing", 0),
                scores.get("audio", 0), scores.get("subtitle", 0),
                scores.get("visual", 0), scores.get("overall", 0),
                int(passed), notes, frame_analysis, _now(),
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_quality_history(self, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM quality_scores ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Content Metadata ────────────────────────────────────────

    def save_content_metadata(
        self, job_id: int, platform: str, title: str, caption: str,
        description: str, hashtags: list[str], variation_index: int = 0,
    ) -> int:
        cur = self.conn.execute(
            """INSERT INTO content_metadata
               (job_id, platform, variation_index, title, caption, description,
                hashtags, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (job_id, platform, variation_index, title, caption, description,
             json.dumps(hashtags), _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_content_variations(self, job_id: int, platform: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM content_metadata WHERE job_id = ? AND platform = ? ORDER BY variation_index",
            (job_id, platform),
        ).fetchall()
        return [dict(r) for r in rows]

    def select_variation(self, metadata_id: int):
        self.conn.execute(
            "UPDATE content_metadata SET is_selected = 1 WHERE id = ?", (metadata_id,)
        )
        self.conn.commit()

    # ── Publish Records ─────────────────────────────────────────

    def save_publish_record(
        self, job_id: int, platform: str, metadata_id: int | None = None,
    ) -> int:
        cur = self.conn.execute(
            "INSERT INTO publish_records (job_id, platform, metadata_id, created_at) VALUES (?, ?, ?, ?)",
            (job_id, platform, metadata_id, _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_publish_status(
        self, record_id: int, status: str, platform_video_id: str = "",
        publish_url: str = "", error_message: str = "",
    ):
        now = _now()
        self.conn.execute(
            """UPDATE publish_records SET status = ?, platform_video_id = ?,
               publish_url = ?, error_message = ?, published_at = ?
               WHERE id = ?""",
            (status, platform_video_id, publish_url, error_message, now, record_id),
        )
        self.conn.commit()

    def get_publish_records(self, job_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM publish_records WHERE job_id = ?", (job_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_published_without_analytics(self, hours_old: int = 48) -> list[dict]:
        """Get published records older than X hours that need analytics pull."""
        rows = self.conn.execute(
            """SELECT pr.* FROM publish_records pr
               LEFT JOIN analytics_data ad ON pr.id = ad.publish_record_id
               WHERE pr.status = 'published'
               AND ad.id IS NULL
               AND pr.published_at <= datetime('now', ? || ' hours')""",
            (f"-{hours_old}",),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Analytics ───────────────────────────────────────────────

    def save_analytics(self, publish_record_id: int, platform: str, data: dict) -> int:
        cur = self.conn.execute(
            """INSERT INTO analytics_data
               (publish_record_id, platform, views, likes, comments, shares,
                watch_time_seconds, avg_view_duration, retention_rate, ctr,
                snapshot_at, raw_data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                publish_record_id, platform,
                data.get("views", 0), data.get("likes", 0),
                data.get("comments", 0), data.get("shares", 0),
                data.get("watch_time_seconds", 0), data.get("avg_view_duration", 0),
                data.get("retention_rate", 0), data.get("ctr", 0),
                _now(), json.dumps(data),
            ),
        )
        self.conn.commit()
        return cur.lastrowid

    # ── Insights ────────────────────────────────────────────────

    def save_insight(self, insight_type: str, summary: str, details: dict | None = None,
                     category: str = "", confidence: float = 0.5) -> int:
        cur = self.conn.execute(
            "INSERT INTO insights (insight_type, category, summary, details, confidence, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (insight_type, category, summary, json.dumps(details or {}), confidence, _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    def get_recent_insights(self, limit: int = 20) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM insights WHERE actionable = 1 ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Bot Status ──────────────────────────────────────────────

    def update_bot_status(self, bot_name: str, state: str, current_job_id: int | None = None):
        now = _now()
        self.conn.execute(
            """UPDATE bot_status SET state = ?, current_job_id = ?, last_active = ?
               WHERE bot_name = ?""",
            (state, current_job_id, now, bot_name),
        )
        self.conn.commit()

    def get_all_bot_status(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM bot_status ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def increment_bot_stats(self, bot_name: str, success: bool, duration_sec: float):
        if success:
            self.conn.execute(
                """UPDATE bot_status SET
                   total_jobs_processed = total_jobs_processed + 1,
                   avg_processing_time_sec = (avg_processing_time_sec * total_jobs_processed + ?) / (total_jobs_processed + 1)
                   WHERE bot_name = ?""",
                (duration_sec, bot_name),
            )
        else:
            self.conn.execute(
                "UPDATE bot_status SET total_errors = total_errors + 1 WHERE bot_name = ?",
                (bot_name,),
            )
        self.conn.commit()

    # ── Pipeline Timing ─────────────────────────────────────────

    def start_timing(self, job_id: int, bot_name: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO pipeline_timing (job_id, bot_name, started_at) VALUES (?, ?, ?)",
            (job_id, bot_name, _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    def stop_timing(self, timing_id: int):
        now = _now()
        self.conn.execute(
            """UPDATE pipeline_timing SET finished_at = ?,
               duration_sec = (julianday(?) - julianday(started_at)) * 86400
               WHERE id = ?""",
            (now, now, timing_id),
        )
        self.conn.commit()

    def get_pipeline_stats(self, job_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM pipeline_timing WHERE job_id = ? ORDER BY started_at", (job_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Reports ─────────────────────────────────────────────────

    def save_report(self, report_type: str, summary: str, data: dict,
                    period_start: str = "", period_end: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO reports (report_type, period_start, period_end, summary, data, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (report_type, period_start, period_end, summary, json.dumps(data), _now()),
        )
        self.conn.commit()
        return cur.lastrowid

    # ── Dashboard Queries ───────────────────────────────────────

    def get_dashboard_summary(self) -> dict:
        """Aggregate data for the dashboard overview."""
        jobs_total = self.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        jobs_completed = self.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = ?", (JobStatus.COMPLETED,)
        ).fetchone()[0]
        jobs_active = self.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status NOT IN (?, ?, ?)",
            (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.DEAD_LETTER),
        ).fetchone()[0]
        jobs_failed = self.conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN (?, ?)",
            (JobStatus.FAILED, JobStatus.DEAD_LETTER),
        ).fetchone()[0]
        avg_quality = self.conn.execute(
            "SELECT AVG(overall_score) FROM quality_scores"
        ).fetchone()[0]

        return {
            "jobs_total": jobs_total,
            "jobs_completed": jobs_completed,
            "jobs_active": jobs_active,
            "jobs_failed": jobs_failed,
            "avg_quality_score": round(avg_quality, 1) if avg_quality else 0,
            "bots": self.get_all_bot_status(),
        }


def _now() -> str:
    return datetime.now().isoformat()


# Singleton database instance
db = Database()
