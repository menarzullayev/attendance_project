"""Attendance endpoints — pending events log."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db import RecognitionEventModel, get_db

router = APIRouter()


# ─── DTOs ───


class AttendanceEventOut(BaseModel):
    id: UUID
    user_id: int
    full_name: str
    role: str
    seen_at: datetime
    camera_id: int
    confidence: float
    snapshot_url: str | None = None


class AttendanceEventsResponse(BaseModel):
    items: list[AttendanceEventOut]
    limit: int
    offset: int


# ─── Endpoints ───


@router.get("/events", response_model=AttendanceEventsResponse)
async def list_events(
    db: Annotated[AsyncSession, Depends(get_db)],
    user_id: int | None = None,
    camera_id: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AttendanceEventsResponse:
    """Pending (not yet synced) recognition events."""
    stmt = select(RecognitionEventModel)
    if user_id is not None:
        stmt = stmt.where(RecognitionEventModel.user_id == user_id)
    if camera_id is not None:
        stmt = stmt.where(RecognitionEventModel.camera_id == camera_id)
    if since is not None:
        stmt = stmt.where(RecognitionEventModel.seen_at >= since)
    if until is not None:
        stmt = stmt.where(RecognitionEventModel.seen_at <= until)

    stmt = stmt.order_by(RecognitionEventModel.seen_at.desc()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).scalars().all()

    return AttendanceEventsResponse(
        items=[
            AttendanceEventOut(
                id=r.id,
                user_id=r.user_id,
                full_name=r.full_name,
                role=r.role,
                seen_at=r.seen_at,
                camera_id=r.camera_id,
                confidence=r.confidence,
                snapshot_url=r.snapshot_url,
            )
            for r in rows
        ],
        limit=limit,
        offset=offset,
    )
