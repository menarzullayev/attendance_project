"""AI worker — consumes camera frames, runs face pipeline, writes events to DB.

Runs GPU/CPU inference in a dedicated ThreadPoolExecutor (blocking ops),
then publishes recognition events to the in-process event bus.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from loguru import logger

import httpx

from config.settings import get_settings
from infrastructure.ai_db import (
    exists_recent_event,
    insert_recognition_event,
    mark_failed,
    mark_synced,
    search_face,
)
from pipeline import FacePipeline
from workers.event_bus import publish


@cache
def _get_pipeline() -> FacePipeline:
    """Singleton — model loaded once, shared across all frames."""
    pipeline = FacePipeline()
    pipeline.warmup()
    return pipeline


def _draw_overlay(frame: np.ndarray, annotations: list[dict[str, Any]]) -> np.ndarray:
    """Draw bounding boxes and labels on frame. Returns a copy."""
    out = frame.copy()
    for ann in annotations:
        x, y, w, h = ann["x"], ann["y"], ann["w"], ann["h"]
        known = ann["known"]
        color = (0, 220, 0) if known else (0, 60, 220)  # green=known, red=unknown

        # Box
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)

        # Label background + text
        label = ann["label"]
        font, scale, thickness = cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1
        (tw, th), _ = cv2.getTextSize(label, font, scale, thickness)
        ty = max(y - 6, th + 4)
        cv2.rectangle(out, (x, ty - th - 4), (x + tw + 6, ty + 2), color, -1)
        cv2.putText(out, label, (x + 3, ty - 2), font, scale, (255, 255, 255), thickness,
                    cv2.LINE_AA)
    return out


def _process_frame(
    camera_id: int, frame: np.ndarray
) -> tuple[list[dict[str, Any]], np.ndarray]:
    """Blocking: detect → embed → match → dedupe → save → return (events, annotated_frame).

    Runs entirely inside ThreadPoolExecutor; no asyncio calls allowed.
    """
    settings = get_settings()
    detections = _get_pipeline().analyze(frame)
    if not detections:
        return [], frame

    events: list[dict[str, Any]] = []
    annotations: list[dict[str, Any]] = []

    for det in detections:
        bbox = det.bbox
        ann_base = {"x": bbox.x, "y": bbox.y, "w": bbox.w, "h": bbox.h}

        if det.embedding is None:
            annotations.append({**ann_base, "known": False, "label": "?"})
            continue

        matches = search_face(
            det.embedding.tobytes(),
            threshold=settings.AI_CONFIDENCE_THRESHOLD,
            top_k=1,
        )
        if not matches:
            annotations.append({**ann_base, "known": False, "label": "Noma'lum"})
            continue

        match = matches[0]
        user_id = int(match["user_id"])
        sammu_user_id = int(match["sammu_user_id"])
        confidence = float(match["similarity"])
        full_name = str(match["full_name"])

        # Always draw the box (even if deduped)
        label = f"{full_name}  {confidence:.0%}"
        annotations.append({**ann_base, "known": True, "label": label})

        if exists_recent_event(user_id, camera_id, within_seconds=settings.AI_DEDUPE_WINDOW_SECONDS):
            logger.bind(user_id=user_id, camera_id=camera_id).debug("dedupe skip")
            continue

        snapshot_url = _save_snapshot(frame, user_id, camera_id)
        seen_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        event_id, outbox_id = insert_recognition_event(
            user_id=user_id,
            sammu_user_id=sammu_user_id,
            full_name=full_name,
            role=str(match["role"]),
            camera_id=camera_id,
            confidence=confidence,
            snapshot_url=snapshot_url,
        )
        events.append({
            "type": "face.recognized",
            "outbox_id": str(outbox_id),
            "sammu_user_id": sammu_user_id,
            "seen_at": seen_at,
            "camera_id": camera_id,
            "confidence": confidence,
            "data": {
                "event_id": str(event_id),
                "user_id": user_id,
                "full_name": full_name,
                "role": match["role"],
                "confidence": round(confidence, 3),
                "camera_id": camera_id,
                "snapshot_url": snapshot_url,
            },
            "timestamp": seen_at,
        })

    annotated = _draw_overlay(frame, annotations)
    return events, annotated


def _save_snapshot(frame: np.ndarray, user_id: int, camera_id: int) -> str | None:
    try:
        storage = get_settings().STORAGE_LOCAL_PATH
        now = datetime.now(timezone.utc)
        sub = Path(storage) / "snapshots" / f"{now:%Y-%m-%d}" / f"cam-{camera_id}"
        sub.mkdir(parents=True, exist_ok=True)
        filename = f"user-{user_id}-{now:%H%M%S%f}.jpg"
        cv2.imwrite(str(sub / filename), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return f"/storage/snapshots/{now:%Y-%m-%d}/cam-{camera_id}/{filename}"
    except Exception:
        logger.exception("snapshot save failed")
        return None


async def _push_to_sammu_now(event: dict[str, Any]) -> None:
    """POST recognized face to sammu.uz immediately. Marks outbox synced/failed."""
    from uuid import UUID
    settings = get_settings()
    if not settings.MASTER_SYNC_ENABLED:
        return
    token = settings.YII2_API_TOKEN.get_secret_value()
    outbox_id = UUID(event["outbox_id"])
    try:
        dt = datetime.fromisoformat(event["seen_at"].replace("Z", "+00:00"))
        ts = int(dt.timestamp())
    except (ValueError, KeyError):
        ts = int(datetime.now(timezone.utc).timestamp())

    form = {
        "user_id": str(event["sammu_user_id"]),
        "camera_id": str(event["camera_id"]),
        "type": "1",
        "threshold": f"{event['confidence']:.4f}",
        "time": str(ts),
    }
    params = {"type": "visit-api", "token": token}
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            r = await client.post(settings.MASTER_SYNC_ENDPOINT, params=params, data=form)
        if r.status_code < 400:
            body = r.json() if r.content else {}
            if body.get("ok"):
                mark_synced([outbox_id])
                logger.bind(user_id=event["sammu_user_id"]).info("visit pushed to sammu.uz")
                return
            mark_failed([outbox_id], f"not-ok: {r.text[:200]}")
        else:
            mark_failed([outbox_id], f"HTTP {r.status_code}: {r.text[:200]}")
    except Exception as exc:
        mark_failed([outbox_id], f"network: {exc}")
        logger.warning("sammu.uz push failed, will retry", error=str(exc)[:120])


async def ai_worker_loop(
    frame_queue: "asyncio.Queue[tuple[int, object]]",
    shutdown: asyncio.Event,
) -> None:
    """Main AI event loop: dequeue frames, process in thread, publish events."""
    loop = asyncio.get_running_loop()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-gpu")

    logger.info("AI worker started")
    try:
        while not shutdown.is_set():
            try:
                camera_id, frame = await asyncio.wait_for(frame_queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue

            try:
                events, annotated = await loop.run_in_executor(
                    executor, _process_frame, camera_id, frame
                )
                from presentation.api.v1.stream import push_frame
                await push_frame(camera_id, annotated)
                _push_tasks: set[asyncio.Task[None]] = set()
                for event in events:
                    await publish(event)
                    # Darhol sammu.uz ga POST — outbox faqat retry uchun
                    task = asyncio.create_task(_push_to_sammu_now(event))
                    _push_tasks.add(task)
                    task.add_done_callback(_push_tasks.discard)
            except Exception:
                logger.exception("AI frame processing failed")
    finally:
        executor.shutdown(wait=False)
        logger.info("AI worker stopped")


async def generate_embedding_for_user(user_id: int, photo_bytes: bytes) -> bool:
    """Generate and save ArcFace embedding for a user photo.

    Called by webhook handler when user.photo_changed is received.
    Runs inference in the shared ThreadPoolExecutor.
    """
    loop = asyncio.get_running_loop()

    def _embed() -> bool:
        from infrastructure.ai_db import upsert_user_embedding

        nparr = np.frombuffer(photo_bytes, dtype=np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            return False
        detections = _get_pipeline().analyze(img)
        if not detections:
            return False
        best = max(detections, key=lambda d: d.detection_score)
        if best.embedding is None:
            return False
        upsert_user_embedding(user_id, best.embedding.tobytes())
        return True

    return await loop.run_in_executor(None, _embed)
