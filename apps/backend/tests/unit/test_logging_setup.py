"""Unit tests — loguru setup_logging() with different env configs."""

from __future__ import annotations

from infrastructure.logging import setup_logging


class TestSetupLogging:
    def test_json_format_does_not_raise(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("LOG_FORMAT", "json")
        monkeypatch.setenv("LOG_LEVEL", "INFO")
        monkeypatch.setenv("DEBUG", "false")
        monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
        from config.settings import get_settings

        get_settings.cache_clear()
        setup_logging()

    def test_text_format_does_not_raise(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("LOG_FORMAT", "text")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DEBUG", "true")
        monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
        from config.settings import get_settings

        get_settings.cache_clear()
        setup_logging()

    def test_production_mode_creates_file_sinks(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("LOG_FORMAT", "json")
        monkeypatch.setenv("LOG_LEVEL", "INFO")
        monkeypatch.setenv("DEBUG", "false")
        log_dir = tmp_path / "logs"
        monkeypatch.setenv("LOG_DIR", str(log_dir))
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        setup_logging()
        assert log_dir.exists()
