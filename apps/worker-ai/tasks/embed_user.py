"""Generate embedding for a user photo (called during Yii2 sync)."""

from __future__ import annotations

import base64

import cv2
import numpy as np
from loguru import logger

from celery_app import celery_app
from tasks.recognize import _get_pipeline


@celery_app.task(name="tasks.embed_user.generate", bind=True, max_retries=3)
def generate_embedding(
    self,  # noqa: ANN001
    user_id: int,
    photo_bytes_b64: str,
) -> dict:
    """Generate 512-dim ArcFace embedding for a user photo.

    Args:
        user_id: Yii2 user ID.
        photo_bytes_b64: Base64-encoded photo (JPEG/PNG).

    Returns:
        {"user_id": ..., "embedding": <b64>, "ok": True} or {"ok": False, "reason": ...}
    """
    try:
        img_bytes = base64.b64decode(photo_bytes_b64)
        nparr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            return {"user_id": user_id, "ok": False, "reason": "invalid_image"}

        pipeline = _get_pipeline()
        detections = pipeline.analyze(img)

        if not detections:
            logger.bind(user_id=user_id).warning("no face in photo")
            return {"user_id": user_id, "ok": False, "reason": "no_face_detected"}

        if len(detections) > 1:
            # Pick highest detection score
            detections = sorted(detections, key=lambda d: d.detection_score, reverse=True)

        embedding = detections[0].embedding
        if embedding is None:
            return {"user_id": user_id, "ok": False, "reason": "embedding_failed"}

        return {
            "user_id": user_id,
            "embedding": base64.b64encode(embedding.tobytes()).decode(),
            "ok": True,
        }

    except Exception as exc:
        logger.exception("embed_user failed")
        raise self.retry(exc=exc, countdown=5) from exc
