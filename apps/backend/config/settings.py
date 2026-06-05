"""Application settings via pydantic-settings.

Loads from config/base.env + config/<environment>.env + secrets.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = PROJECT_ROOT / "config"


def _env_files() -> list[Path]:
    """Build env file load order: base → <env> → secrets."""
    import os

    env = os.getenv("ENVIRONMENT", "development")
    files = [
        CONFIG_DIR / "base.env",
        CONFIG_DIR / f"{env}.env",
        CONFIG_DIR / "secrets" / f"{env}.secrets.env",
    ]
    return [f for f in files if f.exists()]


class Settings(BaseSettings):
    """Strongly-typed application settings."""

    model_config = SettingsConfigDict(
        env_file=_env_files(),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ─── Application ───
    APP_NAME: str = "sammu-attendance-system"
    APP_VERSION: str = "1.0.0"
    API_PREFIX: str = "/api/v1"
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    DEBUG: bool = False

    # ─── Logging ───
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "json"
    # Directory for file logs. Relative "logs" for dev; set to a writable
    # absolute path (e.g. /var/log/sas) under systemd ProtectSystem=strict.
    LOG_DIR: str = "logs"

    # ─── Database ───
    DB_ENGINE: Literal["postgresql", "mysql"] = "postgresql"
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "sas"
    DB_USER: str = "sas_dev"
    DB_PASSWORD: SecretStr = SecretStr("devpass")
    DB_POOL_SIZE: int = 20
    DB_POOL_OVERFLOW: int = 10

    # ─── Redis ───
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: SecretStr = SecretStr("")

    # ─── JWT ───
    JWT_ALGORITHM: str = "RS256"
    JWT_PRIVATE_KEY_PATH: Path | None = None
    JWT_PUBLIC_KEY_PATH: Path | None = None
    JWT_ACCESS_TOKEN_TTL_SECONDS: int = 900
    JWT_REFRESH_TOKEN_TTL_SECONDS: int = 604800

    # ─── AI: Detection (dynamic — production tested) ───
    # Available: yolov11n-face | scrfd_34g_gnkps | buffalo_l
    DETECTION_MODEL: Literal["yolov11n-face", "scrfd_34g_gnkps", "buffalo_l"] = "yolov11n-face"
    # Legacy alias (kept for backward compat with worker-ai .env loaders)
    AI_MODEL_NAME: str = "buffalo_l"
    AI_DEVICE: Literal["cpu", "cuda"] = "cpu"
    AI_PROVIDERS: str = "CPUExecutionProvider"
    AI_DETECTION_SIZE: int = 640
    AI_CONFIDENCE_THRESHOLD: float = Field(default=0.50, ge=0.0, le=1.0)
    AI_DEDUPE_WINDOW_SECONDS: int = 10

    # ─── AI: Recognition (Step 2 — ArcFace embedding) ───
    # Available (production tested):
    #   arcface_mbf   — MobileFaceNet (~13MB),   rank-1 97.80%, 14.9ms — edge/CPU
    #   arcface_r50   — ResNet-50    (~166MB),  rank-1 100%,    23.9ms — production default
    #   arcface_r100  — ResNet-100   (~250MB),  rank-1 100%,    29.2ms — max margin
    RECOGNITION_MODEL: Literal["arcface_mbf", "arcface_r50", "arcface_r100"] = "arcface_r50"

    # ─── Camera (2-camera support) ───
    # Camera 1 — main entrance (kirish)
    CAMERA_1_MODE: Literal["rtsp", "video_file"] = "video_file"
    CAMERA_1_SOURCE: str = "tests/fixtures/sample_streams/main_gate.mp4"
    CAMERA_1_ID: int = 1
    # Camera 2 — exit (chiqish); disabled by default
    CAMERA_2_ENABLED: bool = False
    CAMERA_2_MODE: Literal["rtsp", "video_file"] = "rtsp"
    CAMERA_2_SOURCE: str = ""
    CAMERA_2_ID: int = 2
    # Shared
    TARGET_FPS: float = 5.0
    CAMERA_RTSP_TIMEOUT: int = 10

    # ─── Yii2 Integration ───
    YII2_API_BASE_URL: str = "http://localhost:9999/api/v1"
    YII2_API_TOKEN: SecretStr = SecretStr("mock_token_dev")
    YII2_WEBHOOK_SECRET: SecretStr = SecretStr("mock_secret_dev")

    # ─── Master Sync (Edge → sammu.uz) ───
    MASTER_SYNC_ENABLED: bool = False
    MASTER_SYNC_ENDPOINT: str = ""
    SYNC_BATCH_SIZE: int = 100
    SYNC_INTERVAL_SECONDS: int = 60
    SYNC_MAX_RETRY: int = 6
    SYNC_DEFAULT_VISIT_TYPE: int = 1

    # ─── Storage ───
    STORAGE_BACKEND: Literal["local", "minio", "s3"] = "local"
    STORAGE_LOCAL_PATH: Path = Path("/var/storage/sas")
    SNAPSHOT_RETENTION_DAYS: int = 30
    LOG_RETENTION_DAYS: int = 90

    # ─── Security ───
    CORS_ALLOWED_ORIGINS: str = "http://localhost:8000"
    RATE_LIMIT_PER_MINUTE: int = 100
    SESSION_COOKIE_SECURE: bool = False
    SESSION_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    # ─── Bootstrap (dev only) ───
    BOOTSTRAP_ADMIN_EMAIL: str = "admin@local.dev"
    BOOTSTRAP_ADMIN_PASSWORD: SecretStr = SecretStr("Test1234!")

    # ─── Derived ───
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL."""
        driver = "postgresql+asyncpg" if self.DB_ENGINE == "postgresql" else "mysql+aiomysql"
        pwd = self.DB_PASSWORD.get_secret_value()
        return f"{driver}://{self.DB_USER}:{pwd}@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"

    @property
    def redis_url(self) -> str:
        """Redis connection URL."""
        pwd = self.REDIS_PASSWORD.get_secret_value()
        auth = f":{pwd}@" if pwd else ""
        return f"redis://{auth}{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    @property
    def cors_origins_list(self) -> list[str]:
        """CORS origins as list."""
        return [o.strip() for o in self.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @model_validator(mode="after")
    def _reject_insecure_defaults_in_production(self) -> "Settings":
        if self.ENVIRONMENT != "production":
            return self
        insecure: list[str] = []
        if self.DB_PASSWORD.get_secret_value() == "devpass":
            insecure.append("DB_PASSWORD")
        if self.YII2_WEBHOOK_SECRET.get_secret_value() == "mock_secret_dev":
            insecure.append("YII2_WEBHOOK_SECRET")
        if self.YII2_API_TOKEN.get_secret_value() == "mock_token_dev":
            insecure.append("YII2_API_TOKEN")
        if self.BOOTSTRAP_ADMIN_PASSWORD.get_secret_value() == "Test1234!":
            insecure.append("BOOTSTRAP_ADMIN_PASSWORD")
        if insecure:
            raise ValueError(
                "Insecure default secrets present in production: " + ", ".join(insecure)
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton settings accessor."""
    return Settings()
