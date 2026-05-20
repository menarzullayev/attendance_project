"""Push pending recognition events to sammu.uz Yii2 master."""

from __future__ import annotations

import asyncio
import json
import os
from uuid import uuid4

import httpx
from loguru import logger

from celery_app import celery_app


MASTER_SYNC_ENABLED = os.getenv("MASTER_SYNC_ENABLED", "false").lower() == "true"
MASTER_SYNC_ENDPOINT = os.getenv("MASTER_SYNC_ENDPOINT", "")
YII2_API_TOKEN = os.getenv("YII2_API_TOKEN", "")
EDGE_NODE_ID = os.getenv("EDGE_NODE_ID", "edge-01")
SYNC_BATCH_SIZE = int(os.getenv("SYNC_BATCH_SIZE", "100"))


@celery_app.task(name="tasks.push_events.ship_pending", bind=True, max_retries=6)
def ship_pending(self) -> dict:  # noqa: ANN001
    """Batch up to N pending events and POST to sammu.uz.

    Per ADR-008 (Edge → Master). Idempotency-Key for duplicate detection.
    """
    if not MASTER_SYNC_ENABLED:
        logger.debug("MASTER_SYNC_ENABLED=false, skipping")
        return {"skipped": True}

    if not MASTER_SYNC_ENDPOINT:
        logger.warning("MASTER_SYNC_ENDPOINT not configured")
        return {"skipped": True, "reason": "no_endpoint"}

    return asyncio.run(_ship_batch())


async def _ship_batch() -> dict:
    """Fetch pending events, POST to master, mark synced/failed."""
    # NOTE: Phase 1 — replace with real SQLAlchemy queries
    # For skeleton, return placeholder
    payload: list[dict] = []  # would be filled from sync_outbox

    if not payload:
        return {"sent": 0, "accepted": 0, "rejected": 0}

    idempotency_key = str(uuid4())
    headers = {
        "Authorization": f"Bearer {YII2_API_TOKEN}",
        "Idempotency-Key": idempotency_key,
        "X-Edge-Node-Id": EDGE_NODE_ID,
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30.0, http2=True) as client:
        try:
            response = await client.post(
                MASTER_SYNC_ENDPOINT,
                headers=headers,
                json={"events": payload},
            )
            response.raise_for_status()
            result = response.json()
            logger.bind(
                accepted=result.get("accepted", 0),
                duplicate=result.get("duplicate", 0),
                rejected=result.get("rejected", 0),
            ).info("batch shipped")
            return result
        except httpx.HTTPStatusError as exc:
            logger.bind(status=exc.response.status_code).error("master sync 4xx/5xx")
            raise
        except httpx.RequestError as exc:
            logger.exception("master sync network error")
            raise
