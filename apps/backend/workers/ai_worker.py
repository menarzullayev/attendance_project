"""AI worker — consumes camera frames, runs face pipeline, writes events to DB.

Runs GPU/CPU inference in a dedicated ThreadPoolExecutor (blocking ops),
then publishes recognition events to the in-process event bus.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import (
    exists_recent_event,
    insert_recognition_event,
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


def _process_frame(camera_id: int, frame: np.ndarray) -> list[dict[str, Any]]:
    """Blocking: detect → embed → match → dedupe → save → return events.

    Runs entirely inside ThreadPoolExecutor; no asyncio calls allowed.
    """
    settings = get_settings()
    detections = _get_pipeline().analyze(frame)
    if not detections:
        return []

    events: list[dict[str, Any]] = []
    for det in detections:
        if det.embedding is None:
            continue

        matches = search_face(
            det.embedding.tobytes(),
            threshold=settings.AI_CONFIDENCE_THRESHOLD,
            top_k=1,
        )
        if not matches:
            continue

        match = matches[0]
        user_id = int(match["user_id"])
        confidence = float(match["similarity"])

        if exists_recent_event(user_id, camera_id, within_seconds=settings.AI_DEDUPE_WINDOW_SECONDS):
            logger.bind(user_id=user_id, camera_id=camera_id).debug("dedupe skip")
            continue

        snapshot_url = _save_snapshot(frame, user_id, camera_id)
        event_id = insert_recognition_event(
            user_id=user_id,
            full_name=str(match["full_name"]),
            role=str(match["role"]),
            camera_id=camera_id,
            confidence=confidence,
            snapshot_url=snapshot_url,
        )
        events.append({
            "type": "face.recognized",
            "data": {
                "event_id": str(event_id),
                "user_id": user_id,
                "full_name": match["full_name"],
                "role": match["role"],
                "confidence": round(confidence, 3),
                "camera_id": camera_id,
                "snapshot_url": snapshot_url,
            },
            "timestamp": datetime.utcnow().isoformat() + "Z",
        })

    return events


def _save_snapshot(frame: np.ndarray, user_id: int, camera_id: int) -> str | None:
    try:
        storage = get_settings().STORAGE_LOCAL_PATH
        now = datetime.utcnow()
        sub = Path(storage) / "snapshots" / f"{now:%Y-%m-%d}" / f"cam-{camera_id}"
        sub.mkdir(parents=True, exist_ok=True)
        filename = f"user-{user_id}-{now:%H%M%S%f}.jpg"
        cv2.imwrite(str(sub / filename), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return f"/storage/snapshots/{now:%Y-%m-%d}/cam-{camera_id}/{filename}"
    except Exception:
        logger.exception("snapshot save failed")
        return None


async def ai_worker_loop(
    frame_queue: "asyncio.Queue[tuple[int, object]]",
    shutdown: asyncio.Event,
) -> None:
    """Main AI event loop: dequeue frames, process in thread, publish events."""
    loop = asyncio.get_running_loop()
    # Single worker: GPU inference is sequential by nature
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-gpu")

    logger.info("AI worker started")
    try:
        while not shutdown.is_set():
            try:
                camera_id, frame = await asyncio.wait_for(frame_queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue

            try:
                events = await loop.run_in_executor(executor, _process_frame, camera_id, frame)
                for event in events:
                    await publish(event)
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
