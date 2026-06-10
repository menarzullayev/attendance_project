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

    # File sinks (production) — SAS-17: size-based rotation, 30-day retention
    if not settings.DEBUG:
        log_dir = Path(settings.LOG_DIR)
        log_dir.mkdir(parents=True, exist_ok=True)

        logger.add(
            log_dir / "app.log",
            rotation="100 MB",
            retention=f"{settings.LOG_RETENTION_DAYS} days",
            compression="zip",
            serialize=True,
            level="INFO",
        )

        logger.add(
            log_dir / "errors.log",
            rotation="50 MB",
            retention=f"{settings.LOG_RETENTION_DAYS} days",
            compression="zip",
            level="ERROR",
            backtrace=True,
            diagnose=False,
            serialize=True,
        )

    logger.info(
        "logging configured",
        env=settings.ENVIRONMENT,
        level=settings.LOG_LEVEL,
        format=settings.LOG_FORMAT,
    )
