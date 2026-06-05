"""Periodic sync worker — pushes recognition events to sammu.uz Yii2 master.

Replaces Celery beat + push_events task with a plain asyncio loop.
Runs as a background task inside the FastAPI process.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any
from uuid import UUID

import httpx
from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import fetch_pending_outbox, mark_failed, mark_synced


def _payload_to_form(payload: dict[str, Any]) -> dict[str, str]:
    sammu_user_id = payload.get("sammu_user_id") or payload.get("user_id")
    seen_at = payload.get("seen_at")
    if isinstance(seen_at, str):
        try:
            dt = datetime.fromisoformat(seen_at.replace("Z", "+00:00"))
            ts = int(dt.timestamp())
        except ValueError:
            ts = 0
    elif isinstance(seen_at, (int, float)):
        ts = int(seen_at)
    else:
        ts = 0

    settings = get_settings()
    visit_type = int(payload.get("visit_type") or settings.SYNC_DEFAULT_VISIT_TYPE)
    threshold = float(payload.get("confidence") or 0.0)
    return {
        "user_id": str(sammu_user_id),
        "camera_id": str(payload.get("camera_id", 1)),
        "type": str(visit_type),
        "threshold": f"{threshold:.4f}",
        "time": str(ts),
    }


def _ship_one(
    client: httpx.Client, url: str, params: dict, form: dict
) -> tuple[bool, str, int]:
    try:
        r = client.post(url, params=params, data=form)
    except httpx.RequestError as exc:
        return False, f"network: {exc}", 0
    if r.status_code >= 400:
        return False, f"HTTP {r.status_code}: {r.text[:200]}", r.status_code
    try:
        body = r.json()
    except ValueError:
        return False, f"non-json: {r.text[:200]}", r.status_code
    if not body.get("ok"):
        return False, f"not-ok: {r.text[:200]}", r.status_code
    return True, str(body.get("result", "")), r.status_code


async def _ship_pending() -> dict:
    settings = get_settings()
    token = settings.YII2_API_TOKEN.get_secret_value()
    if not token:
        logger.error("YII2_API_TOKEN missing — skipping sync")
        return {"skipped": True}

    pending = fetch_pending_outbox(limit=settings.SYNC_BATCH_SIZE)
    if not pending:
        return {"sent": 0}

    params_base = {"type": "visit-api", "token": token}
    sent = 0

    def _run_sync() -> int:
        nonlocal sent
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            for row in pending:
                payload = row["payload"]
                if isinstance(payload, str):
                    payload = json.loads(payload)
                outbox_id: UUID = row["id"]

                form = _payload_to_form(payload)
                if form["user_id"] in ("None", "", "0"):
                    mark_failed([outbox_id], "no sammu_user_id mapping")
                    continue

                ok, msg, status = _ship_one(
                    client, settings.MASTER_SYNC_ENDPOINT, params_base, form
                )
                if ok:
                    mark_synced([outbox_id])
                    sent += 1
                elif 400 <= status < 500:
                    mark_failed([outbox_id], msg)
                else:
                    mark_failed([outbox_id], msg)
        return sent

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _run_sync)
    return {"sent": sent}


async def sync_worker_loop(shutdown: asyncio.Event) -> None:
    settings = get_settings()
    logger.info("sync worker started", interval_s=settings.SYNC_INTERVAL_SECONDS)

    while True:
        # Wait for interval OR shutdown
        try:
            await asyncio.wait_for(
                shutdown.wait(), timeout=float(settings.SYNC_INTERVAL_SECONDS)
            )
            break  # shutdown was set
        except asyncio.TimeoutError:
            pass  # interval elapsed — time to sync

        if not settings.MASTER_SYNC_ENABLED:
            continue
        try:
            result = await _ship_pending()
            if result.get("sent", 0):
                logger.info("sync shipped", **result)
        except Exception:
            logger.exception("sync_worker error")

    logger.info("sync worker stopped")
