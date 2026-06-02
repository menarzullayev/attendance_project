"""User endpoints — list, get, current user, attendance history."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from domain.entities import Role
from infrastructure.db import RecognitionEventModel, UserModel, get_db
from presentation.middleware import CurrentUser, get_current_user, require_min_role

router = APIRouter()


# ─── DTOs ───


class UserOut(BaseModel):
    id: int
    full_name: str
    role: str
    group_id: int | None = None
    department_id: int | None = None
    faculty_id: int | None = None
    photo_url: str | None = None
    is_active: bool
    synced_at: datetime


class UserListResponse(BaseModel):
    items: list[UserOut]
    total: int
    limit: int
    offset: int


class AttendanceHistoryItem(BaseModel):
    date: date
    first_seen: datetime
    last_seen: datetime
    event_count: int


class AttendanceHistoryResponse(BaseModel):
    user_id: int
    full_name: str
    days_present: int
    items: list[AttendanceHistoryItem]


class CurrentUserResponse(BaseModel):
    id: int
    email: str
    role: str


# ─── Endpoints ───


@router.get("/me", response_model=CurrentUserResponse)
async def get_me(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUserResponse:
    """Current authenticated user."""
    return CurrentUserResponse(id=user.id, email=user.email, role=user.role.value)


@router.get("", response_model=UserListResponse)
async def list_users(
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
    db: Annotated[AsyncSession, Depends(get_db)],
    role: str | None = Query(default=None, pattern="^(student|teacher|admin)$"),
    faculty_id: int | None = None,
    department_id: int | None = None,
    group_id: int | None = None,
    search: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> UserListResponse:
    """Paginated user list with filters."""
    stmt = select(UserModel).where(UserModel.is_active.is_(True))
    count_stmt = select(func.count(UserModel.id)).where(UserModel.is_active.is_(True))

    if role:
        stmt = stmt.where(UserModel.role == role)
        count_stmt = count_stmt.where(UserModel.role == role)
    if faculty_id is not None:
        stmt = stmt.where(UserModel.faculty_id == faculty_id)
        count_stmt = count_stmt.where(UserModel.faculty_id == faculty_id)
    if department_id is not None:
        stmt = stmt.where(UserModel.department_id == department_id)
        count_stmt = count_stmt.where(UserModel.department_id == department_id)
    if group_id is not None:
        stmt = stmt.where(UserModel.group_id == group_id)
        count_stmt = count_stmt.where(UserModel.group_id == group_id)
    if search:
        stmt = stmt.where(UserModel.full_name.ilike(f"%{search}%"))
        count_stmt = count_stmt.where(UserModel.full_name.ilike(f"%{search}%"))

    total = (await db.execute(count_stmt)).scalar_one()

    stmt = stmt.order_by(UserModel.full_name).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).scalars().all()

    return UserListResponse(
        items=[_user_dto(u) for u in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.TEACHER))],
    user_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserOut:
    """Get user by ID."""
    user = await db.get(UserModel, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _user_dto(user)


@router.get("/{user_id}/attendance", response_model=AttendanceHistoryResponse)
async def get_attendance_history(
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.TEACHER))],
    user_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = Query(default=30, ge=1, le=365),
) -> AttendanceHistoryResponse:
    """User's attendance history (last N days)."""
    user = await db.get(UserModel, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    since = datetime.utcnow() - timedelta(days=days)
    stmt = (
        select(
            func.date(RecognitionEventModel.seen_at).label("day"),
            func.min(RecognitionEventModel.seen_at).label("first_seen"),
            func.max(RecognitionEventModel.seen_at).label("last_seen"),
            func.count(RecognitionEventModel.id).label("event_count"),
        )
        .where(
            RecognitionEventModel.user_id == user_id,
            RecognitionEventModel.seen_at >= since,
        )
        .group_by(func.date(RecognitionEventModel.seen_at))
        .order_by(func.date(RecognitionEventModel.seen_at).desc())
    )
    rows = (await db.execute(stmt)).all()

    items = [
        AttendanceHistoryItem(
            date=r.day,
            first_seen=r.first_seen,
            last_seen=r.last_seen,
            event_count=r.event_count,
        )
        for r in rows
    ]

    return AttendanceHistoryResponse(
        user_id=user.id,
        full_name=user.full_name,
        days_present=len(items),
        items=items,
    )


# ─── Helpers ───


def _user_dto(u: UserModel) -> UserOut:
    return UserOut(
        id=u.id,
        full_name=u.full_name,
        role=u.role,
        group_id=u.group_id,
        department_id=u.department_id,
        faculty_id=u.faculty_id,
        photo_url=u.photo_url,
        is_active=u.is_active,
        synced_at=u.synced_at,
    )
