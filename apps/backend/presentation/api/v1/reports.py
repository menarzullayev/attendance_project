"""Report generation endpoints — PDF + Excel export."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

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


_jobs: dict[str, dict] = {}


@router.post("/generate", response_model=ReportJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def generate(payload: ReportRequest) -> ReportJobResponse:
    job_id = uuid4()
    _jobs[str(job_id)] = {
        "status": "queued",
        "progress": 0,
        "created_at": datetime.utcnow().isoformat(),
        "payload": payload.model_dump_json(),
    }
    return ReportJobResponse(job_id=job_id, status="queued")


@router.get("/{job_id}", response_model=ReportStatusResponse)
async def get_status(job_id: UUID) -> ReportStatusResponse:
    """Poll report generation status."""
    data = _jobs.get(str(job_id))
    if not data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report job not found"
        )

    created_at_str = data.get("created_at")
    completed_at_str = data.get("completed_at")

    return ReportStatusResponse(
        job_id=job_id,
        status=data.get("status", "queued"),
        progress=int(data.get("progress", 0)),
        download_url=data.get("download_url"),
        error=data.get("error"),
        created_at=datetime.fromisoformat(created_at_str) if created_at_str else datetime.utcnow(),
        completed_at=datetime.fromisoformat(completed_at_str) if completed_at_str else None,
    )
