"""Generate face embedding for a user photo (Yii2 sync trigger)."""

from __future__ import annotations

import base64
import os

import cv2
import httpx
import numpy as np
from loguru import logger

from celery_app import celery_app
from infrastructure.db_writer import upsert_user_embedding


YII2_API_BASE_URL = os.getenv("YII2_API_BASE_URL", "http://localhost:9999/api/v1")
YII2_API_TOKEN = os.getenv("YII2_API_TOKEN", "")


@celery_app.task(name="tasks.embed_user.generate", bind=True, max_retries=3)
def generate_embedding(
    self,  # noqa: ANN001
    user_id: int,
    photo_bytes_b64: str,
) -> dict:
    """Generate 512-dim ArcFace embedding from base64-encoded photo."""
    try:
        img_bytes = base64.b64decode(photo_bytes_b64)
        embedding = _embed(img_bytes)
        if embedding is None:
            return {"user_id": user_id, "ok": False, "reason": "no_face"}

        upsert_user_embedding(user_id, embedding.tobytes())
        logger.bind(user_id=user_id).info("embedding generated and saved")
        return {"user_id": user_id, "ok": True}

    except Exception as exc:
        logger.exception("embed_user failed")
        raise self.retry(exc=exc, countdown=5) from exc


@celery_app.task(name="tasks.embed_user.generate_from_url", bind=True, max_retries=3)
def generate_from_url(self, user_id: int, photo_url: str) -> dict:  # noqa: ANN001
    """Download photo from URL, generate embedding, save."""
    try:
        headers = {"Authorization": f"Bearer {YII2_API_TOKEN}"} if YII2_API_TOKEN else {}
        with httpx.Client(timeout=30.0) as client:
            response = client.get(photo_url, headers=headers, follow_redirects=True)
            response.raise_for_status()
            img_bytes = response.content

        embedding = _embed(img_bytes)
        if embedding is None:
            return {"user_id": user_id, "ok": False, "reason": "no_face_detected"}

        upsert_user_embedding(user_id, embedding.tobytes())
        logger.bind(user_id=user_id, url=photo_url).info("embedding from url done")
        return {"user_id": user_id, "ok": True}

    except httpx.HTTPError as exc:
        logger.bind(url=photo_url, error=str(exc)).warning("photo download failed")
        raise self.retry(exc=exc, countdown=10) from exc
    except Exception as exc:
        logger.exception("embed_from_url failed")
        raise self.retry(exc=exc, countdown=10) from exc


def _embed(img_bytes: bytes) -> np.ndarray | None:
    """Detect + embed a face from image bytes. Returns 512-dim float32 or None."""
    from tasks.recognize import _get_pipeline  # lazy import to share singleton

    nparr = np.frombuffer(img_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        return None

    detections = _get_pipeline().analyze(img)
    if not detections:
        return None

    # Best detection (highest score) — handles multi-face photos
    best = max(detections, key=lambda d: d.detection_score)
    return best.embedding
