"""Webhook receivers — Yii2 user CRUD events."""

import asyncio
import hashlib
import hmac
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request, status
from loguru import logger
from pydantic import BaseModel

from config.settings import get_settings
from infrastructure.ai_db import upsert_user
from presentation.ratelimit import limiter

router = APIRouter()


class Yii2WebhookPayload(BaseModel):
    event: Literal[
        "user.created", "user.updated", "user.deleted", "user.photo_changed",
        "faculty.created", "faculty.updated", "faculty.deleted",
        "department.created", "department.updated", "department.deleted",
        "group.created", "group.updated", "group.deleted",
    ]
    timestamp: str
    data: dict[str, Any]


def _verify_signature(body: bytes, signature: str | None) -> bool:
    """HMAC-SHA256 verification (constant-time)."""
    if not signature:
        return False
    settings = get_settings()
    secret = settings.YII2_WEBHOOK_SECRET.get_secret_value()
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


async def _handle_user_event(event: str, data: dict[str, Any]) -> None:
    """Process user.* events: upsert user data and re-generate embedding if needed."""
    user_id = data.get("id")
    if not user_id:
        logger.warning("webhook user event missing id", event=event)
        return

    if event == "user.deleted":
        upsert_user({
            "id": user_id,
            "full_name": data.get("full_name", ""),
            "role": data.get("role", "student"),
            "group_id": data.get("group_id"),
            "department_id": data.get("department_id"),
            "faculty_id": data.get("faculty_id"),
            "photo_url": data.get("photo_url"),
            "email": data.get("email"),
            "phone": data.get("phone"),
            "is_active": False,
        })
        logger.bind(user_id=user_id).info("user deactivated via webhook")
        return

    # user.created / user.updated / user.photo_changed
    from workers.enrollment_worker import enroll_single_user
    ok = await enroll_single_user(int(user_id))
    logger.bind(user_id=user_id, event=event, enrolled=ok).info("webhook user processed")


@router.post("/yii2/user", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("60/minute")
async def yii2_user_webhook(
    request: Request,
    payload: Yii2WebhookPayload,
    x_yii2_signature: Annotated[str | None, Header()] = None,
    x_yii2_event_id: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Receive user CRUD events from sammu.uz Yii2.

    Authenticated via HMAC-SHA256 signature in X-Yii2-Signature header.
    Dispatches processing as a background asyncio task (non-blocking response).
    """
    body = await request.body()
    if not _verify_signature(body, x_yii2_signature):
        logger.warning("webhook signature invalid", event=payload.event)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_signature"
        )

    logger.bind(event=payload.event, event_id=x_yii2_event_id).info("webhook received")

    if payload.event.startswith("user."):
        asyncio.create_task(_handle_user_event(payload.event, payload.data))

    return {"status": "accepted", "event": payload.event}
