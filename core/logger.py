"""
Centralized logging for all bots in AI Content Crew.
Each bot gets its own named logger with file + console output.
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path
from core.config import settings


_initialized = False


def _setup_root_logger():
    """Configure root logger with file and console handlers."""
    global _initialized
    if _initialized:
        return
    _initialized = True

    log_dir = settings.log.log_dir
    log_dir.mkdir(parents=True, exist_ok=True)

    # Daily log file
    today = datetime.now().strftime("%Y-%m-%d")
    log_file = log_dir / f"crew_{today}.log"

    # Format: timestamp | bot name | level | message
    fmt = logging.Formatter(
        "%(asctime)s | %(name)-12s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # File handler — all levels
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    # Console handler — INFO and above
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(getattr(logging, settings.log.level.upper(), logging.INFO))
    ch.setFormatter(fmt)

    root = logging.getLogger("crew")
    root.setLevel(logging.DEBUG)
    root.addHandler(fh)
    root.addHandler(ch)


def get_logger(bot_name: str) -> logging.Logger:
    """
    Get a named logger for a bot.

    Usage:
        from core.logger import get_logger
        log = get_logger("eddie")
        log.info("Processing video: %s", filename)
    """
    _setup_root_logger()
    return logging.getLogger(f"crew.{bot_name}")


def log_job_event(bot_name: str, job_id: int, event: str, details: str = ""):
    """Log a structured job pipeline event."""
    logger = get_logger(bot_name)
    msg = f"[Job #{job_id}] {event}"
    if details:
        msg += f" — {details}"
    logger.info(msg)


def log_error(bot_name: str, error: Exception, context: str = ""):
    """Log an error with optional context."""
    logger = get_logger(bot_name)
    msg = f"ERROR: {type(error).__name__}: {error}"
    if context:
        msg = f"{context} — {msg}"
    logger.error(msg, exc_info=True)
