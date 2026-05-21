"""Push pending recognition events to sammu.uz Yii2 master.

API contract (docs/api_guide.md §3 Visit API):

    POST  https://www.sammu.uz/uz/api?type=visit-api&token=<TOKEN>
    Content-Type: application/x-www-form-urlencoded

    Body (one event per request):
        user_id    : integer (Yii2 server-side ID, NOT our internal users.id)
        camera_id  : integer
        type       : 1 = Keldi (In) | 2 = Ketdi (Out)   default 1
        threshold  : float (recognition confidence, e.g. 0.95)
        time       : BigInt unix timestamp

    Success: {"ok": true, "result": "Success"}

Key differences vs. our earlier batch-JSON design:
    * The endpoint takes ONE event per call (no batching), so we loop here.
    * Auth is `?token=` in the query string, not a header.
    * `confidence` is renamed to `threshold` on the wire.
    * `seen_at` (ISO datetime) becomes `time` (Unix seconds).
    * The Yii2 integer ID is on `users.sammu_user_id`, not `users.id` — the
      outbox payload carries this in the `sammu_user_id` field (with a
      `user_id` fallback for legacy rows).

Retry policy:
    * 4xx → permanent. Mark the outbox row failed; never retried.
    * 5xx / network → transient. Celery retry with exponential backoff.
    * Partial-batch failure: each event is shipped individually, so successes
      land in the DB even if a later event fails.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from loguru import logger

from celery_app import celery_app
from infrastructure.db_access import (
    fetch_pending_outbox,
    mark_failed,
    mark_synced,
)


MASTER_SYNC_ENABLED = os.getenv("MASTER_SYNC_ENABLED", "false").lower() == "true"
# Base URL only — `?type=visit-api&token=…` is appended below.
MASTER_SYNC_ENDPOINT = os.getenv(
    "MASTER_SYNC_ENDPOINT", "https://www.sammu.uz/uz/api"
)
YII2_API_TOKEN = os.getenv("YII2_API_TOKEN", "")
EDGE_NODE_ID = os.getenv("EDGE_NODE_ID", "edge-01")
SYNC_BATCH_SIZE = int(os.getenv("SYNC_BATCH_SIZE", "100"))
SYNC_DEFAULT_VISIT_TYPE = int(os.getenv("SYNC_DEFAULT_VISIT_TYPE", "1"))


def _payload_to_form(payload: dict[str, Any]) -> dict[str, str]:
    """Map an outbox payload to the form fields sammu.uz expects.

    Source fields (written by recognize_tracked.insert_recognition_event):
        event_id, user_id, full_name, role, seen_at, camera_id, confidence,
        snapshot_url, optional: sammu_user_id, visit_type
    """
    # `sammu_user_id` is the ONLY id sammu.uz visit-api understands. If the
    # mapping is missing we MUST refuse to ship — sending our internal
    # `users.id` instead would silently attach the event to the wrong worker
    # on the master (or to nobody if the integer doesn't exist there).
    sammu_user_id = payload.get("sammu_user_id")

    # `seen_at` is ISO 8601 — convert to Unix seconds (BigInt).
    seen_at = payload.get("seen_at")
    if isinstance(seen_at, str):
        from datetime import datetime
        try:
            dt = datetime.fromisoformat(seen_at.replace("Z", "+00:00"))
            ts = int(dt.timestamp())
        except ValueError:
            ts = 0
    elif isinstance(seen_at, (int, float)):
        ts = int(seen_at)
    else:
        ts = 0

    visit_type = int(payload.get("visit_type") or SYNC_DEFAULT_VISIT_TYPE)
    threshold = float(payload.get("confidence") or 0.0)

    return {
        "user_id": str(sammu_user_id),
        "camera_id": str(payload.get("camera_id", 1)),
        "type": str(visit_type),
        "threshold": f"{threshold:.4f}",
        "time": str(ts),
    }


def _ship_one(
    client: httpx.Client, url: str, params: dict[str, str], form: dict[str, str]
) -> tuple[bool, str, int]:
    """POST one visit event. Returns (ok, message, http_status)."""
    try:
        r = client.post(url, params=params, data=form)
    except httpx.RequestError as exc:
        return False, f"network: {exc}", 0

    if r.status_code >= 400:
        return False, f"HTTP {r.status_code}: {r.text[:200]}", r.status_code

    try:
        body = r.json()
    except ValueError:
        return False, f"non-json response: {r.text[:200]}", r.status_code

    if not body.get("ok"):
        return False, f"server replied not-ok: {r.text[:200]}", r.status_code
    return True, str(body.get("result", "")), r.status_code


@celery_app.task(name="tasks.push_events.ship_pending", bind=True, max_retries=6)
def ship_pending(self) -> dict:  # noqa: ANN001
    """Drain the outbox: POST each pending row to sammu.uz visit-api.

    The endpoint accepts ONE event per request, so we loop. Successes are
    marked individually — a single transient failure in the middle of the
    batch will not lose earlier wins.
    """
    if not MASTER_SYNC_ENABLED or not MASTER_SYNC_ENDPOINT:
        logger.debug("master sync disabled, skipping")
        return {"skipped": True}
    if not YII2_API_TOKEN:
        logger.error("YII2_API_TOKEN missing — refusing to push")
        return {"skipped": True, "reason": "no token"}

    pending = fetch_pending_outbox(limit=SYNC_BATCH_SIZE)
    if not pending:
        return {"sent": 0}

    params_base = {"type": "visit-api", "token": YII2_API_TOKEN}

    sent = 0
    failed_permanent: list[str] = []
    transient_error: str | None = None
    transient_status: int = 0

    with httpx.Client(timeout=15.0, follow_redirects=True) as client:
        for row in pending:
            payload = row["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            outbox_id = row["id"]  # already UUID per psycopg

            form = _payload_to_form(payload)
            if form["user_id"] in ("None", "", "0"):
                # Local-only user (no sammu_user_id mapped) — drop permanently
                logger.bind(outbox=str(outbox_id)).warning(
                    "skip — no sammu_user_id on payload, marking failed"
                )
                failed_permanent.append("no_sammu_user_id")
                mark_failed([outbox_id], "no sammu_user_id mapping")
                continue

            ok, msg, status = _ship_one(client, MASTER_SYNC_ENDPOINT, params_base, form)
            if ok:
                mark_synced([outbox_id])
                sent += 1
                logger.bind(
                    user_id=form["user_id"], camera_id=form["camera_id"],
                ).info(f"shipped — {msg}")
                continue

            # Failure handling
            if 400 <= status < 500:
                # Permanent — Yii2 rejected the request body. Don't retry.
                mark_failed([outbox_id], msg)
                failed_permanent.append(msg[:80])
                continue
            # Transient (5xx or network). Mark the outbox row with the error
            # but DON'T mark it failed-permanently — Celery retry will pick it
            # up. Stop the loop so we retry the whole task instead of
            # hammering the server.
            mark_failed([outbox_id], msg)  # records last_error, keeps row pending
            transient_error = msg
            transient_status = status
            break

    if transient_error is not None:
        # Trigger Celery retry with exponential backoff
        retry_in = min(60 * 2 ** self.request.retries, 3600)
        logger.bind(error=transient_error, status=transient_status).warning(
            f"transient error — retrying task in {retry_in}s"
        )
        raise self.retry(countdown=retry_in)

    return {
        "sent": sent,
        "failed_permanent": len(failed_permanent),
    }
