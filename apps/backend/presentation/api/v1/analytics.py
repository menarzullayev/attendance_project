"""Analytics endpoints — aggregations for charts."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db import RecognitionEventModel, UserModel, get_db

router = APIRouter()


# ─── DTOs ───


class DailyTrendItem(BaseModel):
    date: date
    distinct_users: int
    total_events: int


class DailyTrendResponse(BaseModel):
    items: list[DailyTrendItem]
    period_days: int


class RoleBreakdownItem(BaseModel):
    role: str
    count: int


class RoleBreakdownResponse(BaseModel):
    date: date
    items: list[RoleBreakdownItem]
    total: int


class HourlyDistributionItem(BaseModel):
    hour: int
    count: int


class HourlyDistributionResponse(BaseModel):
    date: date
    items: list[HourlyDistributionItem]


class FacultyComparisonItem(BaseModel):
    faculty_id: int
    name: str
    distinct_users: int
    total_events: int


class FacultyComparisonResponse(BaseModel):
    date_from: date
    date_to: date
    items: list[FacultyComparisonItem]


# ─── Endpoints ───


@router.get("/trends/daily", response_model=DailyTrendResponse)
async def daily_trends(
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = Query(default=30, ge=1, le=365),
) -> DailyTrendResponse:
    """Daily attendance trends (last N days)."""
    since = datetime.utcnow() - timedelta(days=days)
    stmt = (
        select(
            func.date(RecognitionEventModel.seen_at).label("day"),
            func.count(func.distinct(RecognitionEventModel.user_id)).label("distinct_users"),
            func.count(RecognitionEventModel.id).label("total_events"),
        )
        .where(RecognitionEventModel.seen_at >= since)
        .group_by(func.date(RecognitionEventModel.seen_at))
        .order_by(func.date(RecognitionEventModel.seen_at))
    )
    rows = (await db.execute(stmt)).all()
    return DailyTrendResponse(
        items=[
            DailyTrendItem(
                date=r.day,
                distinct_users=r.distinct_users,
                total_events=r.total_events,
            )
            for r in rows
        ],
        period_days=days,
    )


@router.get("/breakdown/role", response_model=RoleBreakdownResponse)
async def role_breakdown(
    db: Annotated[AsyncSession, Depends(get_db)],
    target_date: date | None = Query(default=None, alias="date"),
) -> RoleBreakdownResponse:
    """Today's (or given date's) breakdown by role."""
    day = target_date or date.today()
    stmt = (
        select(
            RecognitionEventModel.role,
            func.count(func.distinct(RecognitionEventModel.user_id)).label("count"),
        )
        .where(func.date(RecognitionEventModel.seen_at) == day)
        .group_by(RecognitionEventModel.role)
    )
    rows = (await db.execute(stmt)).all()
    items = [RoleBreakdownItem(role=r.role, count=r.count) for r in rows]
    total = sum(item.count for item in items)
    return RoleBreakdownResponse(date=day, items=items, total=total)


@router.get("/distribution/hourly", response_model=HourlyDistributionResponse)
async def hourly_distribution(
    db: Annotated[AsyncSession, Depends(get_db)],
    target_date: date | None = Query(default=None, alias="date"),
) -> HourlyDistributionResponse:
    """Distribution of recognitions by hour-of-day."""
    day = target_date or date.today()
    stmt = (
        select(
            func.extract("hour", RecognitionEventModel.seen_at).label("hour"),
            func.count(RecognitionEventModel.id).label("count"),
        )
        .where(func.date(RecognitionEventModel.seen_at) == day)
        .group_by(func.extract("hour", RecognitionEventModel.seen_at))
        .order_by(func.extract("hour", RecognitionEventModel.seen_at))
    )
    rows = (await db.execute(stmt)).all()
    return HourlyDistributionResponse(
        date=day,
        items=[
            HourlyDistributionItem(hour=int(r.hour), count=r.count) for r in rows
        ],
    )


@router.get("/comparison/faculty", response_model=FacultyComparisonResponse)
async def faculty_comparison(
    db: Annotated[AsyncSession, Depends(get_db)],
    date_from: date,
    date_to: date | None = None,
) -> FacultyComparisonResponse:
    """Per-faculty attendance comparison."""
    until = date_to or date_from
    from infrastructure.db.models import FacultyModel
    stmt = (
        select(
            UserModel.faculty_id,
            FacultyModel.name_uz.label("faculty_name"),
            func.count(func.distinct(RecognitionEventModel.user_id)).label("distinct_users"),
            func.count(RecognitionEventModel.id).label("total_events"),
        )
        .join(UserModel, UserModel.id == RecognitionEventModel.user_id)
        .outerjoin(FacultyModel, FacultyModel.id == UserModel.faculty_id)
        .where(
            func.date(RecognitionEventModel.seen_at) >= date_from,
            func.date(RecognitionEventModel.seen_at) <= until,
            UserModel.faculty_id.is_not(None),
        )
        .group_by(UserModel.faculty_id, FacultyModel.name_uz)
        .order_by(func.count(RecognitionEventModel.id).desc())
    )
    rows = (await db.execute(stmt)).all()
    return FacultyComparisonResponse(
        date_from=date_from,
        date_to=until,
        items=[
            FacultyComparisonItem(
                faculty_id=r.faculty_id,
                name=r.faculty_name or f"Faculty #{r.faculty_id}",
                distinct_users=r.distinct_users,
                total_events=r.total_events,
            )
            for r in rows
        ],
    )
