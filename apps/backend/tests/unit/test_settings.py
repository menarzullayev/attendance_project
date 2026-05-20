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
    assert settings.DB_ENGINE in ("postgresql", "mysql")


def test_database_url_postgres(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    monkeypatch.setenv("DB_ENGINE", "postgresql")
    monkeypatch.setenv("DB_HOST", "db.example.com")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "test_db")
    monkeypatch.setenv("DB_USER", "tuser")
    monkeypatch.setenv("DB_PASSWORD", "tpass")

    get_settings.cache_clear()
    settings = get_settings()
    url = settings.database_url
    assert "postgresql+asyncpg" in url
    assert "db.example.com:5432" in url
    assert "test_db" in url


def test_database_url_mysql(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    monkeypatch.setenv("DB_ENGINE", "mysql")
    get_settings.cache_clear()
    settings = get_settings()
    assert "mysql+aiomysql" in settings.database_url


def test_redis_url_no_password(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from config.settings import get_settings

    monkeypatch.setenv("REDIS_PASSWORD", "")
    get_settings.cache_clear()
    settings = get_settings()
    assert "localhost:6379" in settings.redis_url
    assert "@" not in settings.redis_url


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

    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    assert get_settings().is_production is True

    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    assert get_settings().is_production is False
