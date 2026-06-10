"""Test Settings loading and derived properties."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    from config.settings import get_settings

    get_settings.cache_clear()


def test_settings_loads_defaults(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    settings = get_settings()
    assert settings.APP_NAME == "sammu-attendance-system"
    assert settings.API_PREFIX == "/api/v1"


def test_database_url_sqlite(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    monkeypatch.setenv("DB_PATH", "/tmp/test.db")
    get_settings.cache_clear()
    settings = get_settings()
    assert "sqlite+aiosqlite" in settings.database_url
    assert "/tmp/test.db" in settings.database_url


def test_cors_origins_list(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000, https://example.com,https://other.com",
    )
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.cors_origins_list == [
        "http://localhost:3000",
        "https://example.com",
        "https://other.com",
    ]


def test_is_production_flag(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    # Production refuses to boot with dev/mock default secrets (HIGH.8),
    # so provide non-default values before asserting the flag.
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("YII2_API_TOKEN", "prod-api-token")
    get_settings.cache_clear()
    assert get_settings().is_production is True

    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    assert get_settings().is_production is False


def test_relative_paths_resolve_against_attendance_home(
    monkeypatch, tmp_path
) -> None:  # type: ignore[no-untyped-def]
    """Relative DB_PATH must resolve to ATTENDANCE_HOME, not process cwd."""
    from config.settings import get_settings

    home = tmp_path / "install"
    home.mkdir()
    (home / "data").mkdir()
    monkeypatch.setenv("ATTENDANCE_HOME", str(home))
    monkeypatch.setenv("DB_PATH", "data/attendance.db")
    monkeypatch.setenv("LOG_DIR", "logs")
    monkeypatch.setenv("STORAGE_LOCAL_PATH", "data/snapshots")
    wrong_cwd = tmp_path / "wrong_cwd"
    wrong_cwd.mkdir()
    monkeypatch.chdir(wrong_cwd)
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.DB_PATH == str((home / "data" / "attendance.db").resolve())
    assert settings.LOG_DIR == str((home / "logs").resolve())
    assert settings.STORAGE_LOCAL_PATH == (home / "data" / "snapshots").resolve()


def test_attendance_env_file_absolute_existing(monkeypatch, tmp_path) -> None:
    env_file = tmp_path / "custom.env"
    env_file.write_text("APP_NAME=custom\n")
    monkeypatch.setenv("ATTENDANCE_ENV_FILE", str(env_file))
    from config.settings import _resolve_env_file
    result = _resolve_env_file()
    assert result == env_file


def test_attendance_env_file_absolute_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("ATTENDANCE_ENV_FILE", str(tmp_path / "nonexistent.env"))
    from config.settings import _resolve_env_file
    result = _resolve_env_file()
    assert result is None


def test_attendance_env_file_relative(monkeypatch, tmp_path) -> None:
    rel = "custom.env"
    (tmp_path / rel).write_text("APP_NAME=rel\n")
    monkeypatch.setenv("ATTENDANCE_ENV_FILE", rel)
    import config.settings as settings_mod
    monkeypatch.setattr(settings_mod, "PROJECT_ROOT", tmp_path)
    result = settings_mod._resolve_env_file()
    assert result is not None


def test_production_rejects_insecure_default_secrets(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """HIGH.8: production must refuse to start with known dev/mock secrets."""
    from config.settings import get_settings

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("YII2_API_TOKEN", "mock_token_dev")
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="Insecure default secret"):
        get_settings()
