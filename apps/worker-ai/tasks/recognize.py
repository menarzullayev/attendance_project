"""Recognition Celery task — RTSP frame → match → save event.

Full pipeline: detect → embed → pgvector search → DB write → Redis publish.
"""

from __future__ import annotations

import base64
import os
from datetime import datetime
from functools import cache

import cv2
import numpy as np
from loguru import logger

from celery_app import celery_app
from infrastructure.db_writer import (
    exists_recent_event,
    insert_recognition_event,
    publish_event,
    search_face,
)
from pipeline import InsightFacePipeline


CONFIDENCE_THRESHOLD = float(os.getenv("AI_CONFIDENCE_THRESHOLD", "0.50"))
DEDUPE_WINDOW = int(os.getenv("AI_DEDUPE_WINDOW_SECONDS", "10"))
SNAPSHOT_DIR = os.getenv("STORAGE_LOCAL_PATH", "/var/storage/sas") + "/snapshots"


@cache
def _get_pipeline() -> InsightFacePipeline:
    """Lazy singleton (load model once per worker process)."""
    providers_env = os.getenv("AI_PROVIDERS", "CPUExecutionProvider")
    providers = [p.strip() for p in providers_env.split(",") if p.strip()]
    return InsightFacePipeline(
        model_name=os.getenv("AI_MODEL_NAME", "buffalo_l"),
        providers=providers,
        det_size=(640, 640),
        ctx_id=0,
    )


@celery_app.task(name="tasks.recognize.process_frame", bind=True, max_retries=2)
def process_frame(
    self,  # noqa: ANN001
    frame_b64: str,
    camera_id: int,
) -> dict:
    """Full pipeline: decode → detect+embed → match → save → publish."""
    try:
        # Decode
        frame = _decode_frame(frame_b64)
        if frame is None:
            return {"faces": 0, "error": "decode_failed"}

        # Detect + embed
        pipeline = _get_pipeline()
        detections = pipeline.analyze(frame)
        if not detections:
            return {"faces": 0}

        events_created = 0
        for det in detections:
            if det.embedding is None:
                continue
            event_id = _process_one(det.embedding, frame, camera_id)
            if event_id:
                events_created += 1

        logger.bind(
            camera_id=camera_id,
            detected=len(detections),
            saved=events_created,
        ).info("frame processed")

        return {"faces": len(detections), "saved": events_created}

    except Exception as exc:
        logger.exception("recognize task failed")
        raise self.retry(exc=exc, countdown=2) from exc


def _decode_frame(frame_b64: str) -> np.ndarray | None:
    """Base64 JPEG → numpy."""
    try:
        frame_bytes = base64.b64decode(frame_b64)
        nparr = np.frombuffer(frame_bytes, np.uint8)
        return cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    except Exception:
        logger.exception("frame decode failed")
        return None


def _process_one(
    embedding: np.ndarray,
    frame: np.ndarray,
    camera_id: int,
) -> str | None:
    """Match → dedupe → save → publish for a single detection."""
    # 1. Vector search
    matches = search_face(embedding.tobytes(), threshold=CONFIDENCE_THRESHOLD, top_k=1)
    if not matches:
        return None

    match = matches[0]
    user_id = match["user_id"]
    confidence = float(match["similarity"])

    # 2. Dedupe
    if exists_recent_event(user_id, camera_id, within_seconds=DEDUPE_WINDOW):
        logger.bind(user_id=user_id).debug("dedupe skip")
        return None

    # 3. Save snapshot
    snapshot_url = _save_snapshot(frame, user_id, camera_id)

    # 4. Insert event
    event_id = insert_recognition_event(
        user_id=user_id,
        full_name=match["full_name"],
        role=match["role"],
        camera_id=camera_id,
        confidence=confidence,
        snapshot_url=snapshot_url,
    )

    # 5. Publish realtime
    publish_event(
        {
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
        }
    )
    return str(event_id)


def _save_snapshot(frame: np.ndarray, user_id: int, camera_id: int) -> str | None:
    """Persist JPEG snapshot to local FS."""
    try:
        from pathlib import Path

        now = datetime.utcnow()
        sub = Path(SNAPSHOT_DIR) / f"{now:%Y-%m-%d}" / f"cam-{camera_id}"
        sub.mkdir(parents=True, exist_ok=True)
        filename = f"user-{user_id}-{now:%H%M%S%f}.jpg"
        path = sub / filename
        cv2.imwrite(str(path), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return f"/storage/snapshots/{now:%Y-%m-%d}/cam-{camera_id}/{filename}"
    except Exception:
        logger.exception("snapshot save failed")
        return None
