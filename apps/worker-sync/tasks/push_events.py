"""Push pending recognition events to sammu.uz Yii2 master (full impl)."""

from __future__ import annotations

import json
import os
from uuid import UUID, uuid4

import httpx
from loguru import logger

from celery_app import celery_app
from infrastructure.db_access import (
    fetch_pending_outbox,
    mark_failed,
    mark_synced,
)


MASTER_SYNC_ENABLED = os.getenv("MASTER_SYNC_ENABLED", "false").lower() == "true"
MASTER_SYNC_ENDPOINT = os.getenv("MASTER_SYNC_ENDPOINT", "")
YII2_API_TOKEN = os.getenv("YII2_API_TOKEN", "")
EDGE_NODE_ID = os.getenv("EDGE_NODE_ID", "edge-01")
SYNC_BATCH_SIZE = int(os.getenv("SYNC_BATCH_SIZE", "100"))


@celery_app.task(name="tasks.push_events.ship_pending", bind=True, max_retries=6)
def ship_pending(self) -> dict:  # noqa: ANN001
    """Batch up to N pending events and POST to sammu.uz.

    Per ADR-008. Idempotency-Key for duplicate detection.
    """
    if not MASTER_SYNC_ENABLED or not MASTER_SYNC_ENDPOINT:
        logger.debug("master sync disabled, skipping")
        return {"skipped": True}

    pending = fetch_pending_outbox(limit=SYNC_BATCH_SIZE)
    if not pending:
        return {"sent": 0}

    events_payload = []
    outbox_ids: list[UUID] = []
    for row in pending:
        payload = row["payload"]
        if isinstance(payload, str):
            payload = json.loads(payload)
        events_payload.append(payload)
        outbox_ids.append(UUID(row["id"]))

    idempotency_key = str(uuid4())
    headers = {
        "Authorization": f"Bearer {YII2_API_TOKEN}",
        "Idempotency-Key": idempotency_key,
        "X-Edge-Node-Id": EDGE_NODE_ID,
        "Content-Type": "application/json",
    }

    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                MASTER_SYNC_ENDPOINT,
                headers=headers,
                json={"events": events_payload},
            )
            response.raise_for_status()
            result = response.json()

        accepted = mark_synced(outbox_ids)
        logger.bind(
            accepted=accepted,
            master_accepted=result.get("accepted", 0),
            master_duplicate=result.get("duplicate", 0),
        ).info("batch shipped")
        return {"sent": accepted, **result}

    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if 400 <= status < 500:
            # Permanent failure — don't retry
            mark_failed(outbox_ids, f"HTTP {status}: {exc.response.text[:200]}")
            logger.bind(status=status).error("master sync rejected (4xx)")
            return {"failed": len(outbox_ids), "status": status}
        # 5xx — temporary, will retry
        mark_failed(outbox_ids, f"HTTP {status}")
        raise self.retry(exc=exc, countdown=min(60 * 2 ** self.request.retries, 3600)) from exc

    except httpx.RequestError as exc:
        mark_failed(outbox_ids, f"network: {exc}")
        logger.bind(error=str(exc)).warning("master sync network error")
        raise self.retry(exc=exc, countdown=min(30 * 2 ** self.request.retries, 1800)) from exc
