"""Health and readiness endpoints — liveness + worker status."""

from __future__ import annotations

import sqlite3
import time as _time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from config.settings import get_settings
from workers.heartbeat import get_ai_last_beat

router = APIRouter()

_AI_WORKER_DEAD_THRESHOLD_S = 30.0


def _ai_worker_status() -> dict[str, Any]:
    last_beat = get_ai_last_beat()
    if last_beat == 0.0:
        return {"alive": False, "last_beat_s": None, "note": "never started"}
    age = _time.monotonic() - last_beat
    alive = age < _AI_WORKER_DEAD_THRESHOLD_S
    return {"alive": alive, "last_beat_s": round(age, 1)}


def _outbox_pending_count() -> int:
    try:
        settings = get_settings()
        conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=1000")
        row = conn.execute(
            "SELECT COUNT(*) FROM sync_outbox WHERE status = 'pending'"
        ).fetchone()
        conn.close()
        return int(row[0]) if row else 0
    except Exception:
        return -1


def _last_event_at() -> str | None:
    try:
        settings = get_settings()
        conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=1000")
        row = conn.execute(
            "SELECT MAX(seen_at) FROM recognition_events"
        ).fetchone()
        conn.close()
        return row[0] if row and row[0] else None
    except Exception:
        return None


def _enrollment_pending_count() -> int:
    try:
        settings = get_settings()
        conn = sqlite3.connect(settings.DB_PATH, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout=1000")
        row = conn.execute(
            "SELECT COUNT(*) FROM users WHERE enrollment_status = 'pending' AND is_active = 1"
        ).fetchone()
        conn.close()
        return int(row[0]) if row else 0
    except Exception:
        return -1


class WorkerStatusResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    timestamp: datetime
    ai_worker: dict
    outbox_pending: int
    enrollment_pending: int
    last_event_at: str | None


class ReadyResponse(BaseModel):
    status: str
    database: bool
    timestamp: datetime


@router.get("/health", response_model=WorkerStatusResponse)
async def health() -> WorkerStatusResponse:
    """Liveness check with worker and outbox status for dashboard widget."""
    settings = get_settings()
    return WorkerStatusResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(timezone.utc),
        ai_worker=_ai_worker_status(),
        outbox_pending=_outbox_pending_count(),
        enrollment_pending=_enrollment_pending_count(),
        last_event_at=_last_event_at(),
    )


@router.get("/ready", response_model=ReadyResponse)
async def ready() -> ReadyResponse:
    """Readiness check — verifies DB file is accessible."""
    db_ok = _outbox_pending_count() >= 0  # -1 means error
    return ReadyResponse(
        status="ok" if db_ok else "degraded",
        database=db_ok,
        timestamp=datetime.now(timezone.utc),
    )
