"""Webhook receivers — Yii2 user CRUD events."""

from __future__ import annotations

import hashlib
import hmac
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Request, status
from loguru import logger
from pydantic import BaseModel

from config.settings import get_settings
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
    Async-dispatches to Celery for processing.
    """
    body = await request.body()
    if not _verify_signature(body, x_yii2_signature):
        logger.warning("webhook signature invalid", event=payload.event)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_signature"
        )

    logger.bind(
        event=payload.event,
        event_id=x_yii2_event_id,
    ).info("webhook received")

    # Dispatch to Celery sync worker (Phase 2: real implementation)
    # celery.send_task("tasks.sync_users.fetch_single_user", kwargs={"user_id": ...})

    return {"status": "accepted", "event": payload.event}
