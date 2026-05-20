"""Report generation endpoints — PDF + Excel export."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from infrastructure.redis import get_redis

router = APIRouter()


# ─── DTOs ───


class ReportRequest(BaseModel):
    """Report generation parameters."""

    report_type: Literal["daily", "weekly", "monthly", "range"] = "daily"
    date_from: date
    date_to: date | None = None
    format: Literal["pdf", "xlsx", "csv"] = "pdf"
    faculty_id: int | None = None
    department_id: int | None = None
    group_id: int | None = None


class ReportJobResponse(BaseModel):
    """Async job creation response."""

    job_id: UUID
    status: Literal["queued", "running", "complete", "failed"] = "queued"
    message: str = "Report generation queued"


class ReportStatusResponse(BaseModel):
    job_id: UUID
    status: Literal["queued", "running", "complete", "failed"]
    progress: int = Field(default=0, ge=0, le=100)
    download_url: str | None = None
    error: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


# ─── Endpoints ───


@router.post("/generate", response_model=ReportJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def generate(payload: ReportRequest) -> ReportJobResponse:
    """Queue a report generation job (Celery task in worker-sync).

    Returns immediately with job_id. Use /reports/{job_id} to poll status.
    """
    job_id = uuid4()
    redis = get_redis()

    # Store job metadata (Redis hash)
    key = f"sas:report:{job_id}"
    await redis.hset(
        key,
        mapping={
            "status": "queued",
            "progress": "0",
            "created_at": datetime.utcnow().isoformat(),
            "payload": payload.model_dump_json(),
        },
    )
    await redis.expire(key, 86400)  # 24h

    # Dispatch to Celery (worker-sync)
    # In Phase 2 full impl: celery.send_task("tasks.reports.generate", ...)

    return ReportJobResponse(job_id=job_id, status="queued")


@router.get("/{job_id}", response_model=ReportStatusResponse)
async def get_status(job_id: UUID) -> ReportStatusResponse:
    """Poll report generation status."""
    redis = get_redis()
    key = f"sas:report:{job_id}"
    data = await redis.hgetall(key)

    if not data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report job not found"
        )

    def _decode(value: bytes | str | None) -> str | None:
        if value is None:
            return None
        return value.decode() if isinstance(value, bytes) else value

    status_str = _decode(data.get(b"status")) or "unknown"
    progress = int(_decode(data.get(b"progress")) or "0")
    download_url = _decode(data.get(b"download_url"))
    error = _decode(data.get(b"error"))
    created_at_str = _decode(data.get(b"created_at"))
    completed_at_str = _decode(data.get(b"completed_at"))

    return ReportStatusResponse(
        job_id=job_id,
        status=status_str,  # type: ignore[arg-type]
        progress=progress,
        download_url=download_url,
        error=error,
        created_at=datetime.fromisoformat(created_at_str) if created_at_str else datetime.utcnow(),
        completed_at=datetime.fromisoformat(completed_at_str) if completed_at_str else None,
    )
