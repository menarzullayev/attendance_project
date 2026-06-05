"""Manual override endpoints — admin corrections for AI misses/false positives."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db import RecognitionEventModel, UserModel, get_db

router = APIRouter()


class ManualPresenceIn(BaseModel):
    user_id: int
    camera_id: int = 0
    note: str | None = Field(default=None, max_length=500)


class DeleteEventResponse(BaseModel):
    deleted: bool
    event_id: UUID


class ManualPresenceResponse(BaseModel):
    event_id: UUID
    user_id: int
    seen_at: datetime
    note: str | None = None


@router.post("/presence", response_model=ManualPresenceResponse, status_code=status.HTTP_201_CREATED)
async def manual_presence(
    payload: ManualPresenceIn,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ManualPresenceResponse:
    """Manually mark a user as present (override AI miss)."""
    user = await db.get(UserModel, payload.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    event = RecognitionEventModel(
        id=uuid4(),
        user_id=user.id,
        full_name=user.full_name,
        role=user.role,
        seen_at=datetime.now(timezone.utc),
        camera_id=payload.camera_id,
        confidence=1.0,
        snapshot_url=None,
        status="pending",
    )
    db.add(event)
    await db.commit()

    return ManualPresenceResponse(
        event_id=event.id,
        user_id=user.id,
        seen_at=event.seen_at,
        note=payload.note,
    )


@router.delete("/events/{event_id}", response_model=DeleteEventResponse)
async def delete_event(
    event_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DeleteEventResponse:
    """Delete a wrong recognition event (false positive)."""
    event = await db.get(RecognitionEventModel, event_id)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    await db.delete(event)
    await db.commit()
    return DeleteEventResponse(deleted=True, event_id=event_id)
