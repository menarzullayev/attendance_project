"""AI worker — consumes camera frames, runs face pipeline, writes events to DB.

Runs GPU/CPU inference in a dedicated ThreadPoolExecutor (blocking ops),
then publishes recognition events to the in-process event bus.

Tracking flow (BYTETrack + Kalman):
  detect → Kalman predict → IoU match → recognize on each frame
  POST to sammu.uz when track expires (absent > max_lost frames).
  Only confirmed tracks expire (min_hits frames seen first).
"""

from __future__ import annotations

import asyncio
import time as _time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

import cv2
import httpx
import numpy as np
from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import (
    insert_recognition_event,
    mark_failed,
    mark_synced,
    search_face,
    upsert_user_embedding,
)
from pipeline import FacePipeline
from pipeline.bytetrack import BYTETracker, STrack
from workers.event_bus import publish
from workers.frame_store import push_frame

# ── Per-camera BYTETracker registry (accessed only from ai-gpu thread) ────────
_trackers: dict[int, BYTETracker] = {}
_tracker_last_active: dict[int, float] = {}
_TRACKER_TTL_S = 300  # remove after 5 min idle


def _cleanup_stale_trackers() -> None:
    now = _time.monotonic()
    stale = [cid for cid, ts in _tracker_last_active.items() if now - ts > _TRACKER_TTL_S]
    for cid in stale:
        _trackers.pop(cid, None)
        _tracker_last_active.pop(cid, None)
        logger.info("stale tracker removed", camera_id=cid)


def _get_tracker(camera_id: int) -> BYTETracker:
    if camera_id not in _trackers:
        fps = get_settings().TARGET_FPS
        _trackers[camera_id] = BYTETracker(
            max_lost=max(5, round(2.0 * fps)),  # ~2 s grace period
            min_hits=max(1, round(0.5 * fps)),  # ~0.5 s minimum presence
        )
    _tracker_last_active[camera_id] = _time.monotonic()
    return _trackers[camera_id]


# ── Pipeline singleton ─────────────────────────────────────────────────────────

@cache
def _get_pipeline() -> FacePipeline:
    pipeline = FacePipeline()
    pipeline.warmup()
    return pipeline


# ── Drawing ────────────────────────────────────────────────────────────────────

def _draw_overlay(frame: np.ndarray, annotations: list[dict[str, Any]]) -> np.ndarray:
    out = frame.copy()
    for ann in annotations:
        x, y, w, h = ann["x"], ann["y"], ann["w"], ann["h"]
        color = (0, 220, 0) if ann["known"] else (0, 60, 220)
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
        label = ann["label"]
        font, scale, thick = cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1
        (tw, th), _ = cv2.getTextSize(label, font, scale, thick)
        ty = max(y - 6, th + 4)
        cv2.rectangle(out, (x, ty - th - 4), (x + tw + 6, ty + 2), color, -1)
        cv2.putText(out, label, (x + 3, ty - 2), font, scale, (255, 255, 255), thick, cv2.LINE_AA)
    return out


# ── Snapshot ───────────────────────────────────────────────────────────────────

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


# ── Recognition helper (extracted to keep _process_frame complexity low) ───────

def _update_recognition(
    track: STrack,
    embedding_bytes: bytes,
    frame: np.ndarray,
    camera_id: int,
    threshold: float,
) -> None:
    """Run embedding search and update track recognition fields in-place."""
    matches = search_face(embedding_bytes, threshold=threshold, top_k=1)
    if not matches:
        return
    m = matches[0]
    sim = float(m["similarity"])
    if not track.recognized:
        track.user_id       = int(m["user_id"])
        track.sammu_user_id = int(m["sammu_user_id"])
        track.full_name     = str(m["full_name"])
        track.role          = str(m["role"])
        track.recognized    = True
        track.snapshot_url  = _save_snapshot(frame, track.user_id, camera_id)
    if sim > track.confidence:
        track.confidence = sim
        logger.bind(tid=track.tid, user_id=track.user_id, conf=f"{sim:.2f}").debug(
            "track confidence updated"
        )


# ── Core frame processing ──────────────────────────────────────────────────────

def _process_frame(
    camera_id: int, frame: np.ndarray
) -> tuple[list[dict[str, Any]], np.ndarray]:
    """Blocking: detect → BYTETrack → recognize → emit events for expired tracks."""
    _cleanup_stale_trackers()
    settings = get_settings()
    detections = _get_pipeline().analyze(frame)
    tracker = _get_tracker(camera_id)

    bboxes = [(d.bbox.x, d.bbox.y, d.bbox.w, d.bbox.h) for d in detections]
    active_tracks, expired_tracks = tracker.update(bboxes)

    annotations: list[dict[str, Any]] = []
    for i, track in enumerate(active_tracks):
        det = detections[i]
        if det.embedding is not None:
            _update_recognition(
                track, det.embedding.tobytes(), frame, camera_id,
                settings.AI_CONFIDENCE_THRESHOLD,
            )
        ann = {"x": det.bbox.x, "y": det.bbox.y, "w": det.bbox.w, "h": det.bbox.h}
        if track.recognized:
            annotations.append({**ann, "known": True,
                                 "label": f"{track.full_name}  {track.confidence:.0%}"})
        else:
            annotations.append({**ann, "known": False, "label": "?"})

    events = _events_from_expired(expired_tracks, camera_id)
    return events, _draw_overlay(frame, annotations)


def _events_from_expired(
    expired_tracks: list[STrack], camera_id: int
) -> list[dict[str, Any]]:
    """Generate DB event + outbox entry for each qualifying expired track."""
    events: list[dict[str, Any]] = []
    for track in expired_tracks:
        if not track.recognized:
            logger.bind(tid=track.tid).debug("track expired, unrecognized — skip")
            continue

        seen_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        event_id, outbox_id = insert_recognition_event(
            user_id=track.user_id,
            sammu_user_id=track.sammu_user_id,
            full_name=track.full_name,
            role=track.role,
            camera_id=camera_id,
            confidence=track.confidence,
            snapshot_url=track.snapshot_url,
        )
        logger.bind(
            tid=track.tid, user_id=track.user_id,
            hits=track.hits, camera_id=camera_id,
        ).info("visit recorded — track expired")

        events.append({
            "type": "face.recognized",
            "outbox_id": str(outbox_id),
            "sammu_user_id": track.sammu_user_id,
            "seen_at": seen_at,
            "camera_id": camera_id,
            "confidence": track.confidence,
            "data": {
                "event_id": str(event_id),
                "user_id": track.user_id,
                "full_name": track.full_name,
                "role": track.role,
                "confidence": round(track.confidence, 3),
                "camera_id": camera_id,
                "snapshot_url": track.snapshot_url,
            },
            "timestamp": seen_at,
        })
    return events


# ── Immediate push to sammu.uz ─────────────────────────────────────────────────

async def _push_to_sammu_now(event: dict[str, Any]) -> None:
    """POST recognized face to sammu.uz immediately. Marks outbox synced/failed."""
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


# ── Main async loop ────────────────────────────────────────────────────────────

async def ai_worker_loop(
    frame_queue: "asyncio.Queue[tuple[int, object]]",
    shutdown: asyncio.Event,
) -> None:
    """Dequeue frames, process in thread, publish events."""
    loop = asyncio.get_running_loop()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-gpu")
    _push_tasks: set[asyncio.Task[None]] = set()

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
                await push_frame(camera_id, annotated)

                for event in events:
                    await publish(event)
                    task = asyncio.create_task(_push_to_sammu_now(event))
                    _push_tasks.add(task)
                    task.add_done_callback(_push_tasks.discard)
            except Exception:
                logger.exception("AI frame processing failed")
    finally:
        executor.shutdown(wait=False)
        if _push_tasks:
            await asyncio.gather(*_push_tasks, return_exceptions=True)
        logger.info("AI worker stopped")


# ── Enrollment helper ──────────────────────────────────────────────────────────

async def generate_embedding_for_user(user_id: int, photo_bytes: bytes) -> bool:
    """Generate and save ArcFace embedding for a user photo."""
    loop = asyncio.get_running_loop()

    def _embed() -> bool:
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
