"""Health and readiness endpoints — liveness + worker status."""

from __future__ import annotations

import time as _time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from config.settings import get_settings
from infrastructure.ai_db import (
    count_enrollment_failed,
    count_enrollment_no_photo,
    count_enrollment_pending,
    count_outbox_pending,
    is_db_accessible,
    max_event_seen_at,
)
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


class WorkerStatusResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    timestamp: datetime
    ai_worker: dict
    outbox_pending: int
    enrollment_pending: int
    enrollment_no_photo: int
    enrollment_failed: int
    last_event_at: str | None


class ReadyResponse(BaseModel):
    status: str
    database: bool
    timestamp: datetime


@router.get("/health", response_model=WorkerStatusResponse)
async def health() -> WorkerStatusResponse:
    """Liveness check with worker and outbox status for dashboard widget."""
    settings = get_settings()
    pending = count_outbox_pending()
    return WorkerStatusResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(UTC),
        ai_worker=_ai_worker_status(),
        outbox_pending=pending,
        enrollment_pending=count_enrollment_pending(),
        enrollment_no_photo=count_enrollment_no_photo(),
        enrollment_failed=count_enrollment_failed(),
        last_event_at=max_event_seen_at(),
    )


@router.get("/ready", response_model=ReadyResponse)
async def ready() -> ReadyResponse:
    """Readiness check — verifies DB file is accessible."""
    db_ok = is_db_accessible()
    return ReadyResponse(
        status="ok" if db_ok else "degraded",
        database=db_ok,
        timestamp=datetime.now(UTC),
    )
