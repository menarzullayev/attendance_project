"""Shadow mode API — Phase 5 pilot launch review endpoints.

During the 1-week shadow mode, AI candidates are buffered in Redis for
human review. Admins confirm/reject each pending event.

Once shadow mode is over, ENABLE_SHADOW_MODE=false → events auto-confirmed.
"""

from __future__ import annotations

import json
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from domain.entities import Role
from infrastructure.redis import get_redis
from presentation.middleware import CurrentUser, require_min_role

router = APIRouter()


SHADOW_KEY = "attendance:shadow:pending"  # Redis list
SHADOW_REVIEWED = "attendance:shadow:reviewed"


class ShadowEvent(BaseModel):
    id: str
    user_id: int
    full_name: str
    confidence: float
    camera_id: int
    snapshot_url: str | None
    detected_at: str
    status: Literal["pending_review", "confirmed", "rejected", "auto_confirmed"]


class ShadowReviewIn(BaseModel):
    event_id: str
    decision: Literal["confirm", "reject"]
    note: str | None = None


class ShadowListResponse(BaseModel):
    items: list[ShadowEvent]
    total: int


class ShadowStatsResponse(BaseModel):
    pending: int
    confirmed: int
    rejected: int
    auto_confirmed: int
    accuracy: float  # confirmed / (confirmed + rejected)


@router.get("/pending", response_model=ShadowListResponse)
async def list_pending(
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
    limit: int = 50,
) -> ShadowListResponse:
    """List pending shadow events awaiting admin review."""
    redis = get_redis()
    raw_items = await redis.lrange(SHADOW_KEY, 0, limit - 1)
    total = await redis.llen(SHADOW_KEY)

    items = []
    for raw in raw_items:
        try:
            data = json.loads(raw)
            items.append(ShadowEvent(**data))
        except (json.JSONDecodeError, ValueError):
            continue

    return ShadowListResponse(items=items, total=total)


@router.post(
    "/review",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ShadowEvent,
)
async def review_event(
    payload: ShadowReviewIn,
    user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
) -> ShadowEvent:
    """Admin confirms or rejects a pending shadow event."""
    redis = get_redis()
    raw_items = await redis.lrange(SHADOW_KEY, 0, -1)

    target = None
    target_idx = -1
    for idx, raw in enumerate(raw_items):
        try:
            data = json.loads(raw)
            if data.get("id") == payload.event_id:
                target = data
                target_idx = idx
                break
        except json.JSONDecodeError:
            continue

    if target is None or target_idx < 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shadow event not found",
        )

    # Update status
    target["status"] = (
        "confirmed" if payload.decision == "confirm" else "rejected"
    )
    target["reviewed_by"] = user.email
    target["reviewed_note"] = payload.note

    # Remove from pending, push to reviewed
    await redis.lrem(SHADOW_KEY, 1, raw_items[target_idx])
    await redis.lpush(SHADOW_REVIEWED, json.dumps(target))
    await redis.ltrim(SHADOW_REVIEWED, 0, 999)  # keep last 1000

    # If confirmed → also save to real recognition_events (TODO Phase 5 wiring)
    # If rejected → log as false positive for AI retraining (TODO)

    return ShadowEvent(**target)


@router.get("/stats", response_model=ShadowStatsResponse)
async def stats(
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
) -> ShadowStatsResponse:
    """Shadow mode accuracy statistics."""
    redis = get_redis()
    pending = await redis.llen(SHADOW_KEY)
    reviewed_raw = await redis.lrange(SHADOW_REVIEWED, 0, -1)

    confirmed = 0
    rejected = 0
    auto_confirmed = 0
    for raw in reviewed_raw:
        try:
            data = json.loads(raw)
            s = data.get("status")
            if s == "confirmed":
                confirmed += 1
            elif s == "rejected":
                rejected += 1
            elif s == "auto_confirmed":
                auto_confirmed += 1
        except json.JSONDecodeError:
            continue

    total_reviewed = confirmed + rejected
    accuracy = (confirmed / total_reviewed) if total_reviewed > 0 else 0.0

    return ShadowStatsResponse(
        pending=pending,
        confirmed=confirmed,
        rejected=rejected,
        auto_confirmed=auto_confirmed,
        accuracy=round(accuracy, 3),
    )


@router.get("/enabled")
async def is_enabled() -> dict[str, bool]:
    """Check if shadow mode is currently active."""
    return {"shadow_mode": os.getenv("ENABLE_SHADOW_MODE", "false").lower() == "true"}
