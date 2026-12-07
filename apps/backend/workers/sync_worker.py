"""Sync worker — drains sync_outbox retries to sammu.uz.

ai_worker pushes each visit the moment its track expires. When that first
attempt fails the row stays in sync_outbox with an exponential-backoff
next_retry_at — but nothing ever read that queue, so a failed push meant the
visit was lost for good. (The live DB held 1975 such rows spanning six weeks,
every one of them stuck at retry_count=1.) This worker is the missing consumer.

Division of labour with ai_worker:
  - ai_worker owns the *first* attempt, right after the event is written.
  - this worker owns every *retry*, plus rows whose first attempt never
    happened because the process died between insert and push.
That split is what keeps the two from pushing the same visit concurrently.
"""

from __future__ import annotations

import asyncio
import json
import time as _time
from pathlib import Path
from typing import Any
from uuid import UUID

from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import (
    fetch_pending_outbox,
    mark_failed,
    mark_synced,
    purge_synced_events,
)
from infrastructure.yii2.visit_sync import (
    build_visit_form_from_payload,
    push_photo_async,
    push_visit_async,
    visit_api_params,
)

# Spacing between retries in a batch. sammu.uz answered the historic backlog
# with HTTP 503, so drain politely rather than replaying it as fast as possible.
_PUSH_SPACING_S = 0.25
_PURGE_INTERVAL_S = 3600.0


def _resolve_snapshot_path(snapshot_url: str | None) -> Path | None:
    prefix = "/storage/snapshots/"
    if not snapshot_url or not snapshot_url.startswith(prefix):
        return None
    return Path(get_settings().STORAGE_LOCAL_PATH).resolve() / snapshot_url[len(prefix) :]


async def _push_one(row: dict[str, Any]) -> bool:
    """Retry a single outbox row. Returns True when sammu.uz accepted it."""
    settings = get_settings()
    token = settings.YII2_API_TOKEN.get_secret_value()
    outbox_id = UUID(str(row["id"]))

    try:
        payload = json.loads(row["payload"])
    except (TypeError, ValueError) as exc:
        # Unparseable payload will never succeed; record it and stop hammering.
        mark_failed([outbox_id], f"bad payload: {exc}")
        logger.bind(outbox_id=str(outbox_id)).error("outbox row has invalid payload")
        return False

    ok, msg, _status, visit_id = await push_visit_async(
        url=settings.YII2_API_BASE_URL,
        params=visit_api_params(token),
        form=build_visit_form_from_payload(payload),
        idempotency_key=str(row["id"]),
    )
    if not ok:
        mark_failed([outbox_id], msg)
        return False

    mark_synced([outbox_id])

    # Best effort — old snapshots may already be gone under retention. The file
    # is left in place either way: the accuracy review reads it, and retention
    # is what removes it.
    photo_path = _resolve_snapshot_path(payload.get("snapshot_url"))
    if visit_id and photo_path and photo_path.exists():
        photo_ok, result = await push_photo_async(
            url=settings.YII2_API_BASE_URL,
            token=token,
            visit_id=visit_id,
            camera_id=int(payload.get("camera_id", 1)),
            photo_path=photo_path,
        )
        if not photo_ok:
            logger.warning("retry photo upload failed", error=result[:120])
    return True


async def _drain_once(limit: int) -> tuple[int, int]:
    """One pass over the due outbox rows. Returns (synced, failed)."""
    rows = fetch_pending_outbox(limit=limit)
    if not rows:
        return 0, 0

    synced = failed = 0
    for i, row in enumerate(rows):
        if await _push_one(row):
            synced += 1
        else:
            failed += 1
        if i + 1 < len(rows):
            await asyncio.sleep(_PUSH_SPACING_S)

    logger.bind(synced=synced, failed=failed, batch=len(rows)).info("outbox retry pass complete")
    return synced, failed


async def sync_worker_loop(shutdown: asyncio.Event) -> None:
    """Retry pending outbox rows every SYNC_INTERVAL_SECONDS."""
    settings = get_settings()

    if not settings.MASTER_SYNC_ENABLED:
        logger.info("sync worker disabled (MASTER_SYNC_ENABLED=false)")
        return

    logger.info("sync worker started", interval_s=settings.SYNC_INTERVAL_SECONDS)
    last_purge = 0.0

    while not shutdown.is_set():
        try:
            await _drain_once(settings.SYNC_BATCH_LIMIT)
        except Exception:
            logger.exception("outbox retry pass failed")

        now = _time.monotonic()
        if now - last_purge > _PURGE_INTERVAL_S:
            last_purge = now
            try:
                removed = purge_synced_events(settings.EVENT_RETENTION_DAYS)
                if removed:
                    logger.info("purged delivered events past retention", removed=removed)
            except Exception:  # pragma: no cover
                logger.exception("event purge failed")  # pragma: no cover

        try:
            await asyncio.wait_for(shutdown.wait(), timeout=float(settings.SYNC_INTERVAL_SECONDS))
        except TimeoutError:
            continue
        else:
            break

    logger.info("sync worker stopped")
