"""Loguru-based structured logging (no print() allowed).

Per CONSTITUTION §2.1: no print(), no logging.getLogger — only loguru.
"""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

from config.settings import get_settings


def setup_logging() -> None:
    """Configure loguru sinks based on environment."""
    settings = get_settings()
    logger.remove()  # remove default

    # Console sink
    if settings.LOG_FORMAT == "json":
        logger.add(
            sys.stdout,
            level=settings.LOG_LEVEL,
            serialize=True,
            backtrace=settings.DEBUG,
            diagnose=settings.DEBUG,
        )
    else:
        logger.add(
            sys.stdout,
            level=settings.LOG_LEVEL,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
                "<level>{level: <8}</level> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
                "<level>{message}</level>"
            ),
        )

    # File sinks (production)
    if not settings.DEBUG:
        log_dir = Path(settings.LOG_DIR)
        log_dir.mkdir(parents=True, exist_ok=True)

        logger.add(
            log_dir / "app_{time:YYYY-MM-DD}.log",
            rotation="00:00",
            retention=f"{settings.LOG_RETENTION_DAYS} days",
            compression="zip",
            serialize=True,
            level="INFO",
        )

        logger.add(
            log_dir / "errors_{time:YYYY-MM-DD}.log",
            rotation="00:00",
            retention="90 days",
            compression="zip",
            level="ERROR",
            backtrace=True,
            diagnose=False,  # don't leak vars in prod
            serialize=True,
        )

    logger.info(
        "logging configured",
        env=settings.ENVIRONMENT,
        level=settings.LOG_LEVEL,
        format=settings.LOG_FORMAT,
    )
