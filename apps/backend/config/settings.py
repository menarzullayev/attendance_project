"""Application settings via pydantic-settings.

Loads from .env at project root.
"""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _binary_install_root() -> Path:  # pragma: no cover
    """Project root when running as dist/binary/attendance-server (frozen)."""
    return Path(sys.executable).resolve().parent.parent.parent  # pragma: no cover


def _ensure_attendance_home() -> None:
    """Set ATTENDANCE_HOME before path resolution if the launcher did not."""
    if os.environ.get("ATTENDANCE_HOME"):
        return
    if getattr(sys, "frozen", False):  # pragma: no cover
        candidate = _binary_install_root()  # pragma: no cover
        if (candidate / ".env").is_file() or (candidate / "data").is_dir():  # pragma: no cover
            os.environ["ATTENDANCE_HOME"] = str(candidate)  # pragma: no cover
            return  # pragma: no cover
    dev_root = Path(__file__).resolve().parents[3]
    if (dev_root / ".env").is_file() or (dev_root / "data").is_dir():
        os.environ.setdefault("ATTENDANCE_HOME", str(dev_root))


def _resolve_project_root() -> Path:
    """Project root — always ATTENDANCE_HOME, never process cwd alone."""
    _ensure_attendance_home()
    if home := os.environ.get("ATTENDANCE_HOME"):
        return Path(home).resolve()
    if getattr(sys, "frozen", False):  # pragma: no cover
        return _binary_install_root()  # pragma: no cover
    return Path(__file__).resolve().parents[3]  # pragma: no cover


PROJECT_ROOT = _resolve_project_root()


def _resolve_env_file() -> Path | None:
    """Which env file should pydantic-settings read.

    We support running 2 instances on one PC by using:
      - ATTENDANCE_ENV_FILE=/path/to/in.env (or out.env)

    When the env file doesn't exist, we return None so BaseSettings
    relies solely on OS environment variables.
    """

    override = os.environ.get("ATTENDANCE_ENV_FILE")
    if override:
        p = Path(override)
        if p.is_absolute():
            return p if p.exists() else None
        return (PROJECT_ROOT / p).resolve() if (PROJECT_ROOT / p).exists() else None

    default = PROJECT_ROOT / ".env"
    return default if default.exists() else None


class Settings(BaseSettings):
    """Strongly-typed application settings."""

    model_config = SettingsConfigDict(
        env_file=_resolve_env_file(),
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
    # in | out | single — log va metrics'da instance ajratish uchun
    INSTANCE_NAME: str = "single"

    # ─── Logging ───
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "json"
    # Relative paths resolve against ATTENDANCE_HOME (see _resolve_paths).
    LOG_DIR: str = "logs"

    # ─── Database ───
    DB_PATH: str = "data/attendance.db"

    # ─── AI: Detection (dynamic — production tested) ───
    # Available: yolov11n-face | scrfd_34g_gnkps | buffalo_l
    DETECTION_MODEL: Literal["yolov11n-face", "scrfd_34g_gnkps", "buffalo_l"] = "yolov11n-face"
    AI_DEVICE: Literal["cpu", "cuda", "auto"] = "auto"
    AI_PROVIDERS: str = "CPUExecutionProvider"
    AI_DETECTION_SIZE: int = 640
    # SAS-12: face detection threshold (lower → more detections, more false positives)
    # Reduce to 0.35-0.40 for low-light environments
    AI_DETECTION_THRESHOLD: float = Field(default=0.50, ge=0.0, le=1.0)
    AI_CONFIDENCE_THRESHOLD: float = Field(default=0.55, ge=0.0, le=1.0)
    # Minimum gap between the best and second-best gallery match. With ~1900
    # enrolled identities a similarity just over the threshold is frequently a
    # near-tie between two people; requiring a margin rejects those instead of
    # silently attributing the visit to whichever scored a hair higher.
    # 0.0 disables the check.
    AI_MATCH_MARGIN: float = Field(default=0.05, ge=0.0, le=1.0)
    # A track's identity is the person most of its accepted frames named (ties: the
    # higher similarity sum), not whoever the first accepted frame named. A visit is
    # recorded only when the winner holds at least this many frames; 1 keeps every
    # track that production recorded before voting (16.6% of visits had one frame).
    AI_MIN_VOTE_FRAMES: int = Field(default=1, ge=1)
    # Wall-clock grace period before an unmatched track is closed and its visit
    # emitted. Frame budgets alone do not pin down a duration.
    AI_TRACK_MAX_LOST_SECONDS: float = Field(default=6.0, gt=0.0)
    # Frames a track must be matched on before it counts as a real person.
    # 0 = derive from TARGET_FPS (half a second). Once the quality gates below
    # are on, qualifying frames become scarce — demanding half a second of them
    # can mean a track never confirms at all, so this needs to be tunable
    # independently of the frame rate.
    AI_TRACK_MIN_HITS: int = Field(default=0, ge=0)

    # ─── AI: Face quality gates (0 = disabled) ───
    # Minimum face box side in pixels. A face too small to carry detail yields a
    # weak embedding that still clears the similarity threshold by luck, so it
    # is cheaper and safer to drop it before alignment than to match on it.
    AI_MIN_FACE_PX: int = Field(default=0, ge=0)
    # Yaw symmetry from the 5-point landmarks: 1.0 = nose centred between the
    # eyes (frontal), falling toward 0 as the head turns to profile. ArcFace is
    # trained on near-frontal crops; profile embeddings drift toward whoever
    # else in the gallery was enrolled at an angle.
    AI_MIN_FACE_FRONTALITY: float = Field(default=0.0, ge=0.0, le=1.0)

    # ─── Recall measurement (off by default) ───
    # A gate that drops a face leaves no trace, so precision is measurable but
    # recall is not: nobody knows how many real people never got recorded. With
    # this on, a random sample of gated faces is put through recognition anyway
    # — purely to record who it *would* have been — and written to
    # rejected_faces. No visit is created and nothing is sent to HEMIS.
    AI_LOG_REJECTIONS: bool = False
    # Fraction of gated faces to run this way. The gates reject tens of
    # thousands of frames a day, so keep it small; 0.05 is ~1.5k rows/day.
    AI_REJECTION_SAMPLE_RATE: float = Field(default=0.05, ge=0.0, le=1.0)
    # Skip inference on very dark frames (false positives in low light).
    AI_MIN_FRAME_BRIGHTNESS: float = Field(default=30.0, ge=0.0, le=255.0)
    # Skip duplicate visit records for same user+camera within this window.
    AI_DEDUPE_WINDOW_SECONDS: int = Field(default=10, ge=0)

    # ─── AI: Recognition (Step 2 — ArcFace embedding) ───
    # Available (production tested):
    #   arcface_mbf   — MobileFaceNet (~13MB),   rank-1 97.80%, 14.9ms — edge/CPU
    #   arcface_r50   — ResNet-50    (~166MB),  rank-1 100%,    23.9ms — production default
    #   arcface_r100  — ResNet-100   (~250MB),  rank-1 100%,    29.2ms — max margin
    RECOGNITION_MODEL: Literal["arcface_mbf", "arcface_r50", "arcface_r100"] = "arcface_r50"

    # ─── Camera (2-camera support) ───
    # Camera 1 — main entrance (kirish)
    CAMERA_SOURCE: str = ""
    CAMERA_ID: int = 1
    # Camera 2 — exit (chiqish); disabled by default
    CAMERA_2_ENABLED: bool = False
    CAMERA_2_SOURCE: str = ""
    CAMERA_2_ID: int = 2
    # Shared
    TARGET_FPS: float = 15.0
    CAMERA_RTSP_TIMEOUT: int = 10

    # ─── Yii2 Integration ───
    YII2_API_BASE_URL: str = "http://localhost:9999/api/v1"
    YII2_API_TOKEN: SecretStr = SecretStr("mock_token_dev")

    # ─── Master Sync (Edge → sammu.uz) ───
    MASTER_SYNC_ENABLED: bool = True
    SYNC_INTERVAL_SECONDS: int = 60
    ENROLLMENT_INTERVAL_SECONDS: int = 21600  # 6 hours
    # Outbox rows drained per sync worker pass.
    SYNC_BATCH_LIMIT: int = Field(default=100, ge=1)
    # Delivered events are kept locally as an audit trail for this long.
    EVENT_RETENTION_DAYS: int = Field(default=90, ge=0)

    # ─── Storage ───
    STORAGE_LOCAL_PATH: Path = Path("data/snapshots")
    # SAS-18: snapshot lifecycle controls
    SAVE_SNAPSHOTS: bool = True
    SNAPSHOT_RETENTION_DAYS: int = 7  # auto-delete after 7 days
    LOG_RETENTION_DAYS: int = 30

    # ─── Alerting: Telegram from inside the worker (decisions 0001.A9, 0002.B7) ───
    # Empty token disables alerts. Admin ids are private chats (each must /start the bot).
    TELEGRAM_BOT_TOKEN: SecretStr = SecretStr("")
    TELEGRAM_ADMIN_IDS: str = ""  # comma-separated Telegram user ids
    ALERT_CHECK_INTERVAL_SECONDS: int = Field(default=30, ge=5)
    ALERT_COOLDOWN_SECONDS: int = Field(default=1800, ge=0)
    ALERT_CAMERA_STALE_SECONDS: int = Field(default=300, ge=30)
    ALERT_INFERENCE_ERRORS: int = Field(default=10, ge=1)  # consecutive failed frames
    ALERT_DISK_PERCENT: float = Field(default=85.0, gt=0, le=100)
    # Off while the sammu.uz visit endpoint answers 503 on purpose (0001.A4).
    ALERT_OUTBOX_ENABLED: bool = False
    ALERT_OUTBOX_THRESHOLD: int = Field(default=100, ge=1)

    # ─── Telegram bot service (python -m workers.telegram_bot; RPT-6 §11) ───
    # Daily report, Tashkent time HH:MM.
    TELEGRAM_REPORT_TIME: str = Field(default="19:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # Nightly accuracy job output (analysis.db); empty leaves the accuracy part out of reports.
    REVIEW_DATA_DIR: str = ""
    # The worker unit the bot watches; empty means attendance@<INSTANCE_NAME>.
    TELEGRAM_WATCH_UNIT: str = ""
    # How long the watched unit may be down before the bot raises an alert.
    TELEGRAM_WATCH_GRACE_SECONDS: int = Field(default=120, ge=30)
    # Weekly report: ISO weekday (1 = Monday) and Tashkent time.
    TELEGRAM_WEEKLY_DAY: int = Field(default=1, ge=1, le=7)
    TELEGRAM_WEEKLY_TIME: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # Public review dashboard for link buttons in reports, e.g. https://review.bugvector.uz; empty = no links.
    TELEGRAM_REVIEW_URL: str = ""

    # ─── Enrolment: duplicate reference photos (RPT-6 14.1) ───
    # A new embedding this close to someone else's is flagged as a duplicate photo; the visit flow is untouched.
    DUPLICATE_PHOTO_SIM: float = Field(default=0.90, gt=0.0, le=1.0)

    # ─── Derived ───
    @property
    def database_url(self) -> str:
        """Async SQLAlchemy URL."""
        return f"sqlite+aiosqlite:///{self.DB_PATH}"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @model_validator(mode="after")
    def _resolve_paths(self) -> Settings:
        """Resolve relative DB/log/storage paths against ATTENDANCE_HOME."""
        root = _resolve_project_root()
        db = Path(self.DB_PATH)
        if not db.is_absolute():
            object.__setattr__(self, "DB_PATH", str((root / db).resolve()))
        log_dir = Path(self.LOG_DIR)
        if not log_dir.is_absolute():
            object.__setattr__(self, "LOG_DIR", str((root / log_dir).resolve()))
        storage = Path(self.STORAGE_LOCAL_PATH)
        if not storage.is_absolute():
            object.__setattr__(self, "STORAGE_LOCAL_PATH", (root / storage).resolve())
        return self

    @model_validator(mode="after")
    def _reject_insecure_defaults_in_production(self) -> Settings:
        if self.ENVIRONMENT != "production":
            return self
        if self.YII2_API_TOKEN.get_secret_value() == "mock_token_dev":
            raise ValueError("Insecure default secret in production: YII2_API_TOKEN")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton settings accessor."""
    return Settings()
