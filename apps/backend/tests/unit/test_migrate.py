"""Unit tests — database migration runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from infrastructure.migrate import _backend_dir, run_migrations


def test_backend_dir_returns_path() -> None:
    result = _backend_dir()
    assert isinstance(result, Path)
    assert result.exists()


def test_run_migrations_skips_when_ini_missing(tmp_path, monkeypatch) -> None:
    """run_migrations must be a no-op when alembic.ini doesn't exist."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    from config.settings import get_settings

    get_settings.cache_clear()
    monkeypatch.setattr("infrastructure.migrate._backend_dir", lambda: tmp_path)
    run_migrations()  # no ini → should log warning and return


def test_run_migrations_applies_head(tmp_path, monkeypatch) -> None:
    """run_migrations runs alembic upgrade head on a real temp SQLite DB."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    from config.settings import get_settings

    get_settings.cache_clear()
    # Use the real backend directory so alembic.ini and script_location are found.
    run_migrations()
    assert (tmp_path / "test.db").exists()


def test_head_adds_identity_vote_columns(tmp_path, monkeypatch) -> None:
    import sqlite3

    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    from config.settings import get_settings

    get_settings.cache_clear()
    run_migrations()
    run_migrations()  # re-running head must not try to add the columns twice
    cols = {
        r[1]
        for r in sqlite3.connect(tmp_path / "test.db").execute("PRAGMA table_info(event_metrics)")
    }
    assert {"votes", "vote_users", "first_user_id", "det_max"} <= cols
