"""Audit log endpoint — admin only."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from domain.entities import Role
from infrastructure.db import AuditLogModel, get_db
from presentation.middleware import CurrentUser, require_min_role

router = APIRouter()


class AuditEntryOut(BaseModel):
    id: int
    actor_id: int | None = None
    actor_email: str | None = None
    action: str
    resource: str | None = None
    ip_address: str | None = None
    timestamp: datetime


class AuditListResponse(BaseModel):
    items: list[AuditEntryOut]
    total: int
    limit: int
    offset: int


@router.get("", response_model=AuditListResponse)
async def list_audit(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.ADMIN))],
    action: str | None = None,
    actor_id: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> AuditListResponse:
    """List audit entries (admin only) with filters."""
    stmt = select(AuditLogModel)
    if action:
        stmt = stmt.where(AuditLogModel.action == action)
    if actor_id is not None:
        stmt = stmt.where(AuditLogModel.actor_id == actor_id)
    if since:
        stmt = stmt.where(AuditLogModel.timestamp >= since)
    if until:
        stmt = stmt.where(AuditLogModel.timestamp <= until)

    stmt = stmt.order_by(AuditLogModel.timestamp.desc()).limit(limit).offset(offset)
    rows = (await db.execute(stmt)).scalars().all()

    return AuditListResponse(
        items=[
            AuditEntryOut(
                id=r.id,
                actor_id=r.actor_id,
                actor_email=r.actor_email,
                action=r.action,
                resource=r.resource,
                ip_address=r.ip_address,
                timestamp=r.timestamp,
            )
            for r in rows
        ],
        total=len(rows),  # approximate; cheap
        limit=limit,
        offset=offset,
    )
