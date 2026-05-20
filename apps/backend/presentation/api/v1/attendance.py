"""Attendance endpoints — today, events, stats (auth-protected)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from domain.entities import Role
from infrastructure.db import RecognitionEventModel, get_db
from presentation.middleware import CurrentUser, require_min_role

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


class TodayPresenceItem(BaseModel):
    user_id: int
    full_name: str
    role: str
    first_seen: datetime
    last_seen: datetime
    event_count: int


class TodayPresenceResponse(BaseModel):
    date: date
    items: list[TodayPresenceItem]
    total_present: int


class AttendanceEventsResponse(BaseModel):
    items: list[AttendanceEventOut]
    limit: int
    offset: int


# ─── Endpoints ───


@router.get("/today", response_model=TodayPresenceResponse)
async def today(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.TEACHER))],
) -> TodayPresenceResponse:
    """Today's distinct attendees with first/last seen times (teacher+ only)."""
    today_date = date.today()
    stmt = (
        select(
            RecognitionEventModel.user_id,
            RecognitionEventModel.full_name,
            RecognitionEventModel.role,
            func.min(RecognitionEventModel.seen_at).label("first_seen"),
            func.max(RecognitionEventModel.seen_at).label("last_seen"),
            func.count(RecognitionEventModel.id).label("event_count"),
        )
        .where(func.date(RecognitionEventModel.seen_at) == today_date)
        .group_by(
            RecognitionEventModel.user_id,
            RecognitionEventModel.full_name,
            RecognitionEventModel.role,
        )
        .order_by(func.min(RecognitionEventModel.seen_at))
    )
    rows = (await db.execute(stmt)).all()

    items = [
        TodayPresenceItem(
            user_id=r.user_id,
            full_name=r.full_name,
            role=r.role,
            first_seen=r.first_seen,
            last_seen=r.last_seen,
            event_count=r.event_count,
        )
        for r in rows
    ]
    return TodayPresenceResponse(
        date=today_date,
        items=items,
        total_present=len(items),
    )


@router.get("/events", response_model=AttendanceEventsResponse)
async def list_events(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
    user_id: int | None = None,
    camera_id: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AttendanceEventsResponse:
    """Filterable, paginated event log (dept_head+ only)."""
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
