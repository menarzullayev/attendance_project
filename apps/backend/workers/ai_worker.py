"""AI worker — consumes camera frames, runs face pipeline, writes events to DB.

Runs as a dedicated thread (not asyncio) to avoid event-loop scheduling overhead.
Publishes recognition events to the in-process event bus via run_coroutine_threadsafe.

Tracking flow (BYTETrack + Kalman):
  detect → Kalman predict → IoU match → recognize on each frame
  POST to sammu.uz when track expires (absent > max_lost frames).
  Only confirmed tracks expire (min_hits frames seen first).
"""

from __future__ import annotations

import asyncio
import queue as _queue
import threading
import time as _time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from infrastructure.stream_writer import RTSPStreamWriter

import cv2
import numpy as np
from loguru import logger

from config.settings import get_settings
from infrastructure.ai_db import (
    exists_recent_event,
    insert_recognition_events_batch,
    mark_failed,
    mark_synced,
    search_face,
    upsert_user_embedding,
)
from pipeline import FacePipeline
from pipeline.bytetrack import BYTETracker, STrack
from workers.event_bus import publish
from workers.heartbeat import record_ai_heartbeat

# ── Per-camera BYTETracker registry ───────────────────────────────────────────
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
            max_lost=max(5, round(2.0 * fps)),
            min_hits=max(1, round(0.5 * fps)),
        )
    _tracker_last_active[camera_id] = _time.monotonic()
    return _trackers[camera_id]


# ── Pipeline singleton (thread-safe — ai_worker + enrollment share one GPU load) ─

_pipeline_lock = threading.Lock()
_pipeline_instance: FacePipeline | None = None


def _get_pipeline() -> FacePipeline:
    global _pipeline_instance  # noqa: PLW0603
    if _pipeline_instance is None:
        with _pipeline_lock:
            if _pipeline_instance is None:
                pipeline = FacePipeline()
                pipeline.warmup()
                _pipeline_instance = pipeline
    return _pipeline_instance


# ── Snapshot ───────────────────────────────────────────────────────────────────

_RETENTION_PURGE_INTERVAL_S = 300.0


class SnapshotManager:
    """Saves per-user snapshots and enforces retention/cap policies."""

    def __init__(self) -> None:
        self._last_purge: float = 0.0

    def save(self, frame: np.ndarray, user_id: int, camera_id: int) -> str | None:
        settings = get_settings()
        if not settings.SAVE_SNAPSHOTS:
            return None
        try:
            storage_root = Path(settings.STORAGE_LOCAL_PATH).resolve()
            now = datetime.now(UTC)
            sub = (storage_root / f"{now:%Y-%m-%d}" / f"cam-{camera_id}").resolve()
            if not sub.is_relative_to(storage_root):  # pragma: no cover
                raise ValueError(f"snapshot path outside storage: {sub}")  # pragma: no cover
            sub.mkdir(parents=True, exist_ok=True)

            self.enforce_retention(storage_root, settings.SNAPSHOT_RETENTION_DAYS)
            self.enforce_cap(storage_root, cap=10_000)

            filename = f"user-{user_id}-{now:%H%M%S%f}.jpg"
            cv2.imwrite(str(sub / filename), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            return f"/storage/snapshots/{now:%Y-%m-%d}/cam-{camera_id}/{filename}"
        except Exception:  # pragma: no cover
            logger.exception("snapshot save failed")  # pragma: no cover
            return None  # pragma: no cover

    def enforce_retention(self, storage_root: Path, retention_days: int) -> None:
        if retention_days <= 0 or not storage_root.exists():
            return
        now = _time.monotonic()
        if now - self._last_purge < _RETENTION_PURGE_INTERVAL_S:
            return
        self._last_purge = now
        cutoff = _time.time() - retention_days * 86400
        for path in storage_root.rglob("*.jpg"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except OSError:  # pragma: no cover
                pass  # pragma: no cover

    def enforce_cap(self, storage_root: Path, cap: int) -> None:
        if not storage_root.exists():
            return
        files = sorted(storage_root.rglob("*.jpg"), key=lambda p: p.stat().st_mtime)
        if len(files) > cap:
            for f in files[: len(files) - cap]:
                try:
                    f.unlink(missing_ok=True)
                except Exception:  # pragma: no cover
                    pass  # pragma: no cover


_snap = SnapshotManager()


# ── Streaming FPS counter ──────────────────────────────────────────────────────

_fps_last_t: float = 0.0
_fps_frames: int = 0
_fps_current: float = 0.0


def _tick_fps() -> float:
    global _fps_last_t, _fps_frames, _fps_current  # noqa: PLW0603
    now = _time.monotonic()
    _fps_frames += 1
    elapsed = now - _fps_last_t
    if elapsed >= 1.0:
        _fps_current = _fps_frames / max(elapsed, 1e-9)
        _fps_frames = 0
        _fps_last_t = now
    return _fps_current


def _annotate_frame(
    frame: np.ndarray,
    active_tracks: list[STrack],
    fps: float,
    scale_w: int = 1280,
    scale_h: int = 720,
) -> np.ndarray:
    orig_h, orig_w = frame.shape[:2]
    # Scale down first — 0.4ms vs 26ms for 4K frame.copy()
    out = cv2.resize(frame, (scale_w, scale_h), interpolation=cv2.INTER_LINEAR)
    sx = scale_w / orig_w
    sy = scale_h / orig_h
    for track in active_tracks:
        x = int(track.bbox[0] * sx)
        y = int(track.bbox[1] * sy)
        w = int(track.bbox[2] * sx)
        h = int(track.bbox[3] * sy)
        color: tuple[int, int, int] = (0, 255, 0) if track.recognized else (0, 165, 255)
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
        label = f"{track.full_name} {track.confidence:.0%}" if track.recognized else "Unknown"
        cv2.putText(
            out, label, (x, max(y - 6, 14)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA
        )
    cv2.putText(
        out, f"FPS {fps:.0f}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA
    )
    return out


# ── Recognition helper ─────────────────────────────────────────────────────────


def _update_recognition(
    track: STrack,
    embedding_bytes: bytes,
    frame: np.ndarray,
    camera_id: int,
    threshold: float,
) -> None:
    matches = search_face(embedding_bytes, threshold=threshold, top_k=1)
    if not matches:
        return
    m = matches[0]
    sim = float(m["similarity"])
    if not track.recognized:
        track.user_id = int(m["user_id"])
        track.sammu_user_id = int(m["sammu_user_id"])
        track.full_name = str(m["full_name"])
        track.role = str(m["role"])
        track.recognized = True
        # local_only: no real sammu_user_id in DB (NULL, fell back to user_id via COALESCE)
        track.local_only = not m.get("has_sammu_mapping", True)
        track.snapshot_url = _snap.save(frame, track.user_id, camera_id)
    track.confidence = max(track.confidence, sim)


# ── Core frame processing ──────────────────────────────────────────────────────


def _process_frame(
    camera_id: int, frame: np.ndarray
) -> tuple[list[dict[str, Any]], np.ndarray | None]:
    """Blocking: detect → BYTETrack → recognize → emit events for expired tracks."""
    _cleanup_stale_trackers()
    settings = get_settings()
    # Sample every 16th pixel — ~0.1ms on 4K vs 12.5ms for full frame.mean()
    if float(frame[::16, ::16].mean()) < settings.AI_MIN_FRAME_BRIGHTNESS:
        return [], None

    detections = _get_pipeline().analyze(frame)
    tracker = _get_tracker(camera_id)

    bboxes = [(d.bbox.x, d.bbox.y, d.bbox.w, d.bbox.h) for d in detections]
    active_tracks, expired_tracks = tracker.update(bboxes)

    for i, track in enumerate(active_tracks):
        det = detections[i]
        if det.embedding is not None:
            _update_recognition(
                track,
                det.embedding.tobytes(),
                frame,
                camera_id,
                settings.AI_CONFIDENCE_THRESHOLD,
            )

    annotated: np.ndarray | None = None
    if settings.STREAM_ENABLED:
        annotated = _annotate_frame(
            frame, active_tracks, _tick_fps(),
            scale_w=settings.STREAM_SCALE_WIDTH,
            scale_h=settings.STREAM_SCALE_HEIGHT,
        )

    return _events_from_expired(expired_tracks, camera_id), annotated


def _events_from_expired(expired_tracks: list[STrack], camera_id: int) -> list[dict[str, Any]]:
    """Batch DB insert for expired recognized tracks, return event dicts."""
    settings = get_settings()
    dedupe_s = settings.AI_DEDUPE_WINDOW_SECONDS
    recognized = [t for t in expired_tracks if t.recognized]
    if not recognized:
        return []

    seen_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Batch insert all events in one DB transaction (SAS-09)
    batch: list[dict[str, Any]] = []
    inserted_tracks: list[STrack] = []
    for t in recognized:
        if t.user_id and exists_recent_event(t.user_id, camera_id, dedupe_s):
            logger.bind(user_id=t.user_id, camera_id=camera_id).debug(
                "visit deduped — recent event exists", window_s=dedupe_s
            )
            continue
        batch.append(
            {
                "user_id": t.user_id,
                "sammu_user_id": t.sammu_user_id,
                "full_name": t.full_name,
                "role": t.role,
                "camera_id": camera_id,
                "confidence": t.confidence,
                "snapshot_url": t.snapshot_url,
                "local_only": t.local_only,
            }
        )
        inserted_tracks.append(t)
    if not batch:
        return []
    results = insert_recognition_events_batch(batch, seen_at)

    events: list[dict[str, Any]] = []
    for track, (event_id, outbox_id) in zip(inserted_tracks, results, strict=True):
        logger.bind(
            tid=track.tid,
            user_id=track.user_id,
            hits=track.hits,
            camera_id=camera_id,
        ).info("visit recorded — track expired")
        events.append(
            {
                "type": "face.recognized",
                "outbox_id": str(outbox_id) if outbox_id else None,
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
            }
        )
    return events


# ── Immediate push to sammu.uz ─────────────────────────────────────────────────


async def _push_to_sammu_now(event: dict[str, Any]) -> None:
    """POST recognized face to sammu.uz immediately. Marks outbox synced/failed."""
    settings = get_settings()
    if not settings.MASTER_SYNC_ENABLED or not event.get("outbox_id"):
        return
    token = settings.YII2_API_TOKEN.get_secret_value()
    outbox_id = UUID(event["outbox_id"])

    from infrastructure.yii2.visit_sync import (
        build_visit_form,
        push_visit_async,
        visit_api_params,
    )

    form = build_visit_form(
        sammu_user_id=event["sammu_user_id"],
        camera_id=event["camera_id"],
        seen_at=event.get("seen_at"),
        visit_type=int(event.get("visit_type") or settings.SYNC_DEFAULT_VISIT_TYPE),
        confidence=event.get("confidence"),
    )
    ok, msg, _status = await push_visit_async(
        url=settings.YII2_API_BASE_URL,
        params=visit_api_params(token),
        form=form,
        idempotency_key=event["outbox_id"],
    )
    if ok:
        mark_synced([outbox_id])
        logger.bind(user_id=event["sammu_user_id"]).info("visit pushed to sammu.uz")
    else:
        mark_failed([outbox_id], msg)
        if "network" in msg:
            logger.warning("sammu.uz push failed, will retry", error=msg[:120])


# ── Main async loop ────────────────────────────────────────────────────────────


def ai_worker_loop(
    frame_queue: _queue.Queue,
    shutdown: asyncio.Event,
    loop: asyncio.AbstractEventLoop,
    stream_writer: RTSPStreamWriter | None = None,
) -> None:
    """Dedicated AI thread — processes frames directly, schedules async callbacks on loop."""
    _stream_started = False
    _frame_count = 0
    _fps_log_last = _time.monotonic()

    logger.info("AI worker started")
    try:
        while not shutdown.is_set():
            try:
                camera_id, frame = frame_queue.get(timeout=1.0)
            except _queue.Empty:
                continue

            try:
                events, annotated = _process_frame(camera_id, frame)
                record_ai_heartbeat()
                _frame_count += 1
                _now = _time.monotonic()
                if _now - _fps_log_last >= 10.0:
                    logger.debug(f"AI thread fps={round(_frame_count / (_now - _fps_log_last), 1)}")
                    _frame_count = 0
                    _fps_log_last = _now

                if stream_writer is not None and annotated is not None:
                    if not _stream_started:
                        h, w = annotated.shape[:2]
                        stream_writer.start(w, h)
                        _stream_started = True
                    stream_writer.push_frame(annotated)

                for event in events:
                    if not loop.is_closed():
                        asyncio.run_coroutine_threadsafe(publish(event), loop)
                    if event.get("outbox_id") and not loop.is_closed():
                        asyncio.run_coroutine_threadsafe(_push_to_sammu_now(event), loop)
            except Exception:
                logger.exception("AI frame processing failed")
    finally:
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
