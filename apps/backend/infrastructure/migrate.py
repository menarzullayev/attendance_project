"""Programmatic Alembic migrations — used on application startup."""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger


def _backend_dir() -> Path:
    if getattr(sys, "frozen", False):  # pragma: no cover
        meipass = getattr(sys, "_MEIPASS", "")  # pragma: no cover
        if meipass:  # pragma: no cover
            return Path(meipass)  # pragma: no cover
    return Path(__file__).resolve().parents[1]


def run_migrations() -> None:
    """Apply pending Alembic revisions (idempotent)."""
    from alembic import command  # type: ignore[attr-defined]
    from alembic.config import Config

    from config.settings import get_settings

    backend = _backend_dir()
    ini = backend / "alembic.ini"
    if not ini.exists():
        logger.warning("alembic.ini not found — skipping migrations", path=str(ini))
        return

    settings = get_settings()
    sync_url = settings.database_url.replace("sqlite+aiosqlite", "sqlite")

    cfg = Config(str(ini))
    cfg.set_main_option("sqlalchemy.url", sync_url)
    # In Python mode, Alembic resolves `script_location` relative to CWD.
    # Anchor it to the backend directory to avoid "Path doesn't exist" errors.
    script_dir = backend / "alembic"
    cfg.set_main_option("script_location", str(script_dir))
    command.upgrade(cfg, "head")
    logger.info("database migrations applied")
