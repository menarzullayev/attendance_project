"""AI worker — consumes camera frames, runs face pipeline, writes events to DB.

Runs GPU/CPU inference in a dedicated ThreadPoolExecutor (blocking ops),
then publishes recognition events to the in-process event bus.

Tracking flow:
  detect → IoU-match to existing tracks → recognize on first good embedding
  POST to sammu.uz when track is "lost" (absent > GRACE_FRAMES frames)
  Minimum MIN_FRAMES visibility before counting as a real presence.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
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
)
from pipeline import FacePipeline
from workers.event_bus import publish

# ── Tracker constants ─────────────────────────────────────────────────────────
# Camera runs at 5 fps (see camera.py target_fps=5.0)
_MIN_FRAMES = 3    # ~0.6 s minimum presence before counting as a real visit
_GRACE_FRAMES = 10 # ~2 s absent before declaring track "lost"
_IOU_THRESHOLD = 0.25


# ── Track dataclass ───────────────────────────────────────────────────────────

@dataclass
class _Track:
    tid: int
    bbox: tuple[int, int, int, int]  # (x, y, w, h)
    frames_seen: int = 1
    frames_lost: int = 0
    user_id: int | None = None
    sammu_user_id: int | None = None
    full_name: str | None = None
    role: str | None = None
    confidence: float = 0.0
    recognized: bool = False
    snapshot_url: str | None = None


class _SimpleTracker:
    """Greedy IoU tracker — no external dependencies."""

    def __init__(self) -> None:
        self._tracks: dict[int, _Track] = {}
        self._next_id = 1

    @staticmethod
    def _iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        iw = max(0, min(ax + aw, bx + bw) - max(ax, bx))
        ih = max(0, min(ay + ah, by + bh) - max(ay, by))
        inter = iw * ih
        union = aw * ah + bw * bh - inter
        return inter / union if union > 0 else 0.0

    def update(
        self,
        detections: list[tuple[int, int, int, int]],
    ) -> tuple[list[_Track], list[_Track]]:
        """Match detections to tracks via greedy IoU.

        Returns (active_tracks_per_detection, lost_tracks).
        active_tracks[i] is the track for detections[i].
        lost_tracks have exceeded the grace period.
        """
        living = list(self._tracks.values())

        # Build IoU pairs and sort descending
        pairs: list[tuple[float, int, int]] = []  # (iou, det_idx, track_tid)
        for di, det in enumerate(detections):
            for trk in living:
                iou = self._iou(det, trk.bbox)
                if iou > _IOU_THRESHOLD:
                    pairs.append((iou, di, trk.tid))
        pairs.sort(key=lambda x: -x[0])

        matched_di: set[int] = set()
        matched_tid: set[int] = set()
        det_to_track: dict[int, _Track] = {}

        for _, di, tid in pairs:
            if di in matched_di or tid in matched_tid:
                continue
            trk = self._tracks[tid]
            trk.bbox = detections[di]
            trk.frames_seen += 1
            trk.frames_lost = 0
            det_to_track[di] = trk
            matched_di.add(di)
            matched_tid.add(tid)

        # New tracks for unmatched detections
        for di, det in enumerate(detections):
            if di not in matched_di:
                t = _Track(tid=self._next_id, bbox=det)
                self._next_id += 1
                self._tracks[t.tid] = t
                det_to_track[di] = t

        # Increment lost counter for unmatched existing tracks
        for trk in living:
            if trk.tid not in matched_tid:
                trk.frames_lost += 1

        # Collect and remove lost tracks
        lost = [t for t in self._tracks.values() if t.frames_lost > _GRACE_FRAMES]
        for t in lost:
            del self._tracks[t.tid]

        active = [det_to_track[di] for di in range(len(detections))]
        return active, lost


# ── Per-camera tracker registry (accessed only from ai-gpu thread) ─────────────

_trackers: dict[int, _SimpleTracker] = {}


def _get_tracker(camera_id: int) -> _SimpleTracker:
    if camera_id not in _trackers:
        _trackers[camera_id] = _SimpleTracker()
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


# ── Core frame processing ──────────────────────────────────────────────────────

def _process_frame(
    camera_id: int, frame: np.ndarray
) -> tuple[list[dict[str, Any]], np.ndarray]:
    """Blocking: detect → track → recognize → emit events for lost tracks.

    Events are generated only when a track is "lost" (person left frame)
    AND was visible for at least MIN_FRAMES frames.
    """
    settings = get_settings()
    detections = _get_pipeline().analyze(frame)
    tracker = _get_tracker(camera_id)

    if not detections:
        # Advance tracker with no detections (increments frames_lost for all tracks)
        _, lost_tracks = tracker.update([])
        return _events_from_lost(lost_tracks, frame, camera_id), frame

    bboxes = [(d.bbox.x, d.bbox.y, d.bbox.w, d.bbox.h) for d in detections]
    active_tracks, lost_tracks = tracker.update(bboxes)

    annotations: list[dict[str, Any]] = []
    for i, track in enumerate(active_tracks):
        det = detections[i]
        ann = {"x": det.bbox.x, "y": det.bbox.y, "w": det.bbox.w, "h": det.bbox.h}

        # Attempt recognition on every unrecognized track with a valid embedding
        if det.embedding is not None:
            matches = search_face(
                det.embedding.tobytes(),
                threshold=settings.AI_CONFIDENCE_THRESHOLD,
                top_k=1,
            )
            if matches:
                m = matches[0]
                sim = float(m["similarity"])
                if not track.recognized:
                    track.user_id = int(m["user_id"])
                    track.sammu_user_id = int(m["sammu_user_id"])
                    track.full_name = str(m["full_name"])
                    track.role = str(m["role"])
                    track.recognized = True
                    track.snapshot_url = _save_snapshot(frame, track.user_id, camera_id)
                if sim > track.confidence:
                    # Keep the best (maximum) similarity across all frames
                    track.confidence = sim
                    logger.bind(
                        tid=track.tid, user_id=track.user_id, conf=f"{sim:.2f}"
                    ).debug("track confidence updated")

        if track.recognized:
            label = f"{track.full_name}  {track.confidence:.0%}"
            annotations.append({**ann, "known": True, "label": label})
        else:
            annotations.append({**ann, "known": False, "label": "?"})

    events = _events_from_lost(lost_tracks, frame, camera_id)
    annotated = _draw_overlay(frame, annotations)
    return events, annotated


def _events_from_lost(
    lost_tracks: list[_Track], frame: np.ndarray, camera_id: int
) -> list[dict[str, Any]]:
    """Generate DB event + outbox entry for each qualifying lost track."""
    events: list[dict[str, Any]] = []
    for track in lost_tracks:
        if not track.recognized:
            logger.bind(tid=track.tid).debug("track lost, unrecognized — skip")
            continue
        if track.frames_seen < _MIN_FRAMES:
            logger.bind(
                tid=track.tid, frames=track.frames_seen, min=_MIN_FRAMES
            ).debug("track lost, too short — skip")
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
            tid=track.tid,
            user_id=track.user_id,
            frames=track.frames_seen,
            camera_id=camera_id,
        ).info("visit recorded — track lost")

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
                from presentation.api.v1.stream import push_frame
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
        logger.info("AI worker stopped")


# ── Enrollment helper ──────────────────────────────────────────────────────────

async def generate_embedding_for_user(user_id: int, photo_bytes: bytes) -> bool:
    """Generate and save ArcFace embedding for a user photo."""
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
