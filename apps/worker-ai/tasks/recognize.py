"""Recognition Celery task — main entry point from RTSP loop."""

from __future__ import annotations

import base64
import os
from functools import cache

import cv2
import numpy as np
from loguru import logger

from celery_app import celery_app
from pipeline import InsightFacePipeline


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
    self,  # noqa: ANN001  (Celery self)
    frame_b64: str,
    camera_id: int,
) -> dict:
    """Process a single frame: detect → embed → return matches.

    Args:
        frame_b64: Base64-encoded JPEG.
        camera_id: Source camera ID.

    Returns:
        {"faces": [{bbox, confidence, embedding (b64)}], "camera_id": ...}
    """
    try:
        # Decode frame
        frame_bytes = base64.b64decode(frame_b64)
        nparr = np.frombuffer(frame_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if frame is None:
            logger.bind(camera_id=camera_id).warning("frame decode failed")
            return {"faces": [], "camera_id": camera_id, "error": "decode_failed"}

        # Run pipeline
        pipeline = _get_pipeline()
        detections = pipeline.analyze(frame)

        # Serialize results
        faces = []
        for d in detections:
            if d.embedding is None:
                continue
            faces.append(
                {
                    "bbox": {
                        "x": d.bbox.x,
                        "y": d.bbox.y,
                        "w": d.bbox.w,
                        "h": d.bbox.h,
                    },
                    "detection_score": d.detection_score,
                    "embedding": base64.b64encode(d.embedding.tobytes()).decode(),
                }
            )

        logger.bind(
            camera_id=camera_id,
            face_count=len(faces),
        ).info("frame processed")

        return {"faces": faces, "camera_id": camera_id}

    except Exception as exc:
        logger.exception("recognize task failed")
        raise self.retry(exc=exc, countdown=2) from exc
