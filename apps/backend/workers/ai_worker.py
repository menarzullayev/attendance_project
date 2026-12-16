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
import json
import queue as _queue
import re
import threading
import time as _time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

import cv2
import numpy as np
from loguru import logger

from config.settings import get_settings
from infrastructure import health
from infrastructure.ai_db import (
    exists_recent_event,
    get_app_state,
    insert_event_review_data,
    insert_recognition_events_batch,
    insert_rejected_faces,
    mark_failed,
    mark_synced,
    search_face,
    set_app_state,
    upsert_user_embedding,
)
from pipeline import FaceDetection, FacePipeline, RejectedFace
from pipeline.bytetrack import BYTETracker, STrack

# ── Per-camera BYTETracker registry ───────────────────────────────────────────
_trackers: dict[int, BYTETracker] = {}
_tracker_last_active: dict[int, float] = {}
_TRACKER_TTL_S = 300  # remove after 5 min idle


def _cleanup_stale_trackers() -> list[tuple[int, list[STrack]]]:
    """Retire idle per-camera trackers, handing back their still-open tracks.

    Dropping the tracker outright discarded any confirmed track that had not
    expired yet, so a recognised person whose camera then went quiet never got
    a visit recorded. Their tracks are flushed out here and emitted by the
    caller instead.
    """
    now = _time.monotonic()
    stale = [cid for cid, ts in _tracker_last_active.items() if now - ts > _TRACKER_TTL_S]
    harvested: list[tuple[int, list[STrack]]] = []
    for cid in stale:
        tracker = _trackers.pop(cid, None)
        _tracker_last_active.pop(cid, None)
        pending = tracker.flush() if tracker is not None else []
        if pending:
            harvested.append((cid, pending))
        logger.info("stale tracker removed", camera_id=cid, flushed_tracks=len(pending))
    return harvested


def _get_tracker(camera_id: int) -> BYTETracker:
    if camera_id not in _trackers:
        settings = get_settings()
        fps = settings.TARGET_FPS
        grace_s = settings.AI_TRACK_MAX_LOST_SECONDS
        min_hits = settings.AI_TRACK_MIN_HITS or max(1, round(0.5 * fps))
        _trackers[camera_id] = BYTETracker(
            # Frame budget assumes the camera feed really runs at TARGET_FPS;
            # max_lost_seconds is what actually bounds the grace period when
            # the AI thread processes slower than that.
            max_lost=max(5, round(grace_s * fps)),
            min_hits=min_hits,
            max_lost_seconds=grace_s,
        )
        logger.bind(camera_id=camera_id, min_hits=min_hits, max_lost_s=grace_s).info(
            "tracker created"
        )
    _tracker_last_active[camera_id] = _time.monotonic()
    return _trackers[camera_id]


# ── In-memory recent-event dedup (cross-batch, no DB roundtrip) ────────────────
# Maps (user_id, camera_id) -> monotonic timestamp of last emitted event.
# Used together with exists_recent_event() so a burst of expired tracks in the
# same batch doesn't generate duplicate visits for the same user.
_last_event_ts: dict[tuple[int, int], float] = {}


def _seen_recently(user_id: int, camera_id: int, window_s: float) -> bool:
    last = _last_event_ts.get((user_id, camera_id))
    if last is None:
        return False
    return (_time.monotonic() - last) < window_s


def _mark_seen(user_id: int, camera_id: int) -> None:
    _last_event_ts[(user_id, camera_id)] = _time.monotonic()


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
_DAY_DIR = re.compile(r"\d{4}-\d{2}-\d{2}")


class SnapshotManager:
    """Saves per-user snapshots and enforces retention/cap policies."""

    def __init__(self) -> None:
        # monotonic() starts near 0 after a boot: -inf makes the first check run at once
        self._last_purge: float = float("-inf")
        self._last_cap_check: float = float("-inf")

    def save(self, frame: np.ndarray, user_id: int, camera_id: int) -> str | None:
        """Store the capture exactly as the camera saw it.

        Deliberately un-annotated. A reviewer judging identity must not be shown
        the name the system guessed — seeing it first turns the check into
        confirmation rather than verification. The dashboard draws the box and
        label on demand from event_metrics instead, so the reveal is a choice.
        """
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
            self.enforce_cap(storage_root, cap=20_000)

            filename = f"user-{user_id}-{now:%H%M%S%f}.jpg"
            cv2.imwrite(str(sub / filename), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            return f"/storage/snapshots/{now:%Y-%m-%d}/cam-{camera_id}/{filename}"
        except Exception:  # pragma: no cover
            logger.exception("snapshot save failed")  # pragma: no cover
            return None  # pragma: no cover

    @staticmethod
    def annotate(
        frame: np.ndarray,
        camera_id: int,
        bbox: tuple[float, float, float, float] | None,
        full_name: str | None,
        confidence: float | None,
    ) -> np.ndarray:
        out = frame.copy()
        fh, fw = out.shape[:2]

        # Scale font/thickness proportionally to frame height (baseline: 720p)
        scale = max(fh / 720.0, 1.0)
        cam_scale = round(scale * 0.8, 1)
        thick = max(int(scale * 2), 2)
        txt_thick = max(int(scale * 1.5), 2)

        # Box stays on the face so it is obvious who was matched.
        if bbox is not None:
            x, y, w, h = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
            cv2.rectangle(out, (x, y), (x + w, y + h), (0, 220, 0), thick)

        # Name + confidence go to the bottom-right, smaller than the old
        # over-the-face label. Each uploaded image is a single recognised
        # person, so a detached corner label is never ambiguous — and it no
        # longer covers the face.
        if full_name or confidence is not None:
            name_scale = round(scale * 0.7, 1)
            name_thick = max(int(scale), 1)
            label = full_name or ""
            if confidence is not None:
                label = f"{label} {confidence:.0%}".strip()
            pad = int(scale * 6)
            # Lift above the Hikvision "Camera NN" OSD burned into that corner.
            bottom_margin = int(scale * 40)
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, name_scale, name_thick)
            bx2, by2 = fw - pad, fh - bottom_margin
            bx1, by1 = bx2 - (tw + pad * 2), by2 - (th + pad * 2)
            cv2.rectangle(out, (bx1, by1), (bx2, by2), (0, 200, 0), -1)
            cv2.putText(
                out,
                label,
                (bx1 + pad, by2 - pad),
                cv2.FONT_HERSHEY_SIMPLEX,
                name_scale,
                (0, 0, 0),
                name_thick,
                cv2.LINE_AA,
            )

        # camera id — top left
        cam_label = f"CAM-{camera_id}"
        pad2 = int(scale * 6)
        (cw, ch), _ = cv2.getTextSize(cam_label, cv2.FONT_HERSHEY_SIMPLEX, cam_scale, txt_thick)
        cv2.rectangle(out, (0, 0), (cw + pad2 * 2, ch + pad2 * 2), (0, 0, 0), -1)
        cv2.putText(
            out,
            cam_label,
            (pad2, ch + pad2),
            cv2.FONT_HERSHEY_SIMPLEX,
            cam_scale,
            (0, 220, 220),
            txt_thick,
            cv2.LINE_AA,
        )

        return out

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
        # Day folders (YYYY-MM-DD, UTC) past the cutoff are removed once empty;
        # rmdir refuses a non-empty folder, so no file is ever deleted here.
        cutoff_day = datetime.fromtimestamp(cutoff, UTC).strftime("%Y-%m-%d")
        for day in storage_root.iterdir():
            if not (day.is_dir() and _DAY_DIR.fullmatch(day.name) and day.name < cutoff_day):
                continue
            for sub in [*sorted(day.rglob("*"), reverse=True), day]:
                if sub.is_dir():
                    try:
                        sub.rmdir()
                    except OSError:
                        pass

    def enforce_cap(self, storage_root: Path, cap: int) -> None:
        if not storage_root.exists():
            return
        # rglob + stat over the whole snapshot tree on every single saved visit
        # is O(files) per recognition; throttle it like enforce_retention.
        now = _time.monotonic()
        if now - self._last_cap_check < _RETENTION_PURGE_INTERVAL_S:
            return
        self._last_cap_check = now
        files = sorted(storage_root.rglob("*.jpg"), key=lambda p: p.stat().st_mtime)
        if len(files) > cap:
            for f in files[: len(files) - cap]:
                try:
                    f.unlink(missing_ok=True)
                except Exception:  # pragma: no cover
                    pass  # pragma: no cover


_snap = SnapshotManager()


# ── Streaming FPS counter ──────────────────────────────────────────────────────

# ── Recognition helper ─────────────────────────────────────────────────────────


def _update_recognition(
    track: STrack,
    det: FaceDetection,
    frame: np.ndarray,
    camera_id: int,
    threshold: float,
    margin: float = 0.0,
    faces_in_frame: int = 0,
    frame_brightness: float = 0.0,
) -> None:
    """Match one detection against the gallery and fold the result into the track.

    Also accumulates everything the accuracy review needs: the shortlist behind
    the decision, the quality of the frame it was made on, and how the score
    behaved across the whole track. Recomputing any of that afterwards from a
    stored JPEG is impossible, so it is captured at the moment of the decision.
    """
    # Search unfiltered, then apply the acceptance threshold ourselves. Letting
    # search_face filter first hid the runner-up whenever it fell below the
    # threshold — which is precisely the near-tie case the margin check exists
    # to catch, and the one a reviewer most needs to see.
    if det.embedding is None:
        return
    matches = search_face(det.embedding.tobytes(), threshold=0.0, top_k=3)
    if not matches:
        return
    m = matches[0]
    sim = float(m["similarity"])
    gap = sim - float(matches[1]["similarity"]) if len(matches) > 1 else None
    if sim < threshold:
        return
    # Reject near-ties: over a ~1900-identity gallery, two people scoring within
    # a hair of each other means the top hit carries no real evidence, and
    # attributing the visit to it writes someone else's attendance.
    if margin > 0.0 and gap is not None and gap < margin:
        # INFO, not DEBUG: this drops a visit that would otherwise be
        # recorded, so its rate has to be measurable at the production log
        # level before anyone tunes AI_MATCH_MARGIN.
        logger.bind(
            camera_id=camera_id,
            top_user_id=m["user_id"],
            runner_up_user_id=matches[1]["user_id"],
            similarity=round(sim, 4),
            gap=round(gap, 4),
        ).info("ambiguous match rejected — margin too small")
        return

    uid = int(m["user_id"])
    track.recognized = True
    if track.first_user_id is None:
        track.first_user_id = uid  # who the pre-vote logic would have recorded

    # Running score statistics over the whole track — a single lucky frame
    # looks very different from a match that held steady while the person
    # walked through, and only the stats can tell them apart later.
    track.recognized_frames += 1
    track.sim_sum += sim
    track.sim_min = sim if track.sim_min is None else min(track.sim_min, sim)
    track.sim_max = sim if track.sim_max is None else max(track.sim_max, sim)

    # Every accepted frame is a vote for the person it matched. Fixing the identity
    # at the first accepted frame recorded a far, blurry first match even when the
    # rest of the walk-through named someone else — and the snapshot (the best
    # frame) then showed that other person under the recorded name.
    vote = track.votes.get(uid)
    if vote is None:
        vote = track.votes[uid] = {
            "n": 0,
            "sim_sum": 0.0,
            "best_sim": 0.0,
            "sammu_user_id": int(m["sammu_user_id"]),
            "full_name": str(m["full_name"]),
            "role": str(m["role"]),
            # no real sammu_user_id in DB (NULL, fell back to user_id via COALESCE)
            "local_only": not m.get("has_sammu_mapping", True),
        }
    vote["n"] += 1
    vote["sim_sum"] += sim
    # Each candidate keeps its own best frame, so the snapshot always shows the winner.
    if sim > vote["best_sim"]:
        vote.update(
            best_sim=sim,
            best_frame=frame.copy(),
            best_bbox=(det.bbox.x, det.bbox.y, det.bbox.w, det.bbox.h),
            best_frontality=det.frontality,
            best_det_score=det.detection_score,
            best_margin=gap,
            best_faces_in_frame=faces_in_frame,
            best_frame_brightness=frame_brightness,
            best_candidates=[
                {
                    "rank": i + 1,
                    "user_id": int(c["user_id"]),
                    "full_name": c.get("full_name"),
                    "similarity": float(c["similarity"]),
                }
                for i, c in enumerate(matches)
            ],
        )
    _apply_vote_leader(track)


def _apply_vote_leader(track: STrack) -> None:
    """Point the track's identity and best-frame fields at the current vote leader."""
    uid, v = max(track.votes.items(), key=lambda kv: (kv[1]["n"], kv[1]["sim_sum"]))
    track.user_id = uid
    track.sammu_user_id = v["sammu_user_id"]
    track.full_name = v["full_name"]
    track.role = v["role"]
    track.local_only = v["local_only"]
    track.confidence = track.best_sim = v["best_sim"]
    track.best_frame = v["best_frame"]
    track.best_bbox = v["best_bbox"]
    track.best_frontality = v["best_frontality"]
    track.best_det_score = v["best_det_score"]
    track.best_margin = v["best_margin"]
    track.best_faces_in_frame = v["best_faces_in_frame"]
    track.best_frame_brightness = v["best_frame_brightness"]
    track.best_candidates = v["best_candidates"]


# ── Core frame processing ──────────────────────────────────────────────────────


def _process_frame(camera_id: int, frame: np.ndarray) -> list[dict[str, Any]]:
    """Blocking: detect → BYTETrack → recognize → emit events for expired tracks."""
    settings = get_settings()

    # Tracks flushed from retired trackers still owe a visit — emit them even
    # when this frame itself is skipped below.
    events: list[dict[str, Any]] = []
    for stale_camera_id, pending in _cleanup_stale_trackers():
        events.extend(_events_from_expired(pending, stale_camera_id))

    # Sample every 16th pixel — ~0.1ms on 4K vs 12.5ms for full frame.mean()
    brightness = float(frame[::16, ::16].mean())
    if brightness < settings.AI_MIN_FRAME_BRIGHTNESS:
        return events

    # Recall sample: gated faces are normally invisible, so a fraction of them
    # is put through recognition anyway to record who was turned away.
    rejected: list[RejectedFace] | None = [] if settings.AI_LOG_REJECTIONS else None
    detections = _get_pipeline().analyze(frame, collect_rejected=rejected)
    if rejected:
        _record_rejected(rejected, camera_id, brightness)

    tracker = _get_tracker(camera_id)

    bboxes = [(d.bbox.x, d.bbox.y, d.bbox.w, d.bbox.h) for d in detections]
    active_tracks, expired_tracks = tracker.update(bboxes)

    for i, track in enumerate(active_tracks):
        det = detections[i]
        track.det_max = max(track.det_max, det.detection_score)
        if det.embedding is not None:
            _update_recognition(
                track,
                det,
                frame,
                camera_id,
                settings.AI_CONFIDENCE_THRESHOLD,
                settings.AI_MATCH_MARGIN,
                faces_in_frame=len(detections),
                frame_brightness=brightness,
            )

    events.extend(_events_from_expired(expired_tracks, camera_id))
    return events


def _record_rejected(
    rejected: list[RejectedFace],
    camera_id: int,
    brightness: float,
) -> None:
    """Resolve each sampled gated face to an identity and store it."""
    settings = get_settings()
    seen_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows: list[dict[str, Any]] = []
    for rf in rejected:
        matched_id = matched_name = similarity = margin = None
        if rf.embedding is not None:
            # No threshold here on purpose: the question is who this face
            # resembles at all, not whether it would have cleared the bar.
            matches = search_face(rf.embedding.tobytes(), threshold=0.0, top_k=2)
            if matches:
                matched_id = int(matches[0]["user_id"])
                matched_name = matches[0]["full_name"]
                similarity = round(float(matches[0]["similarity"]), 4)
                if len(matches) > 1:
                    margin = round(similarity - float(matches[1]["similarity"]), 4)
        rows.append(
            {
                "seen_at": seen_at,
                "camera_id": camera_id,
                "reason": rf.reason,
                "face_px": rf.face_px,
                "bbox_x": rf.bbox[0],
                "bbox_y": rf.bbox[1],
                "bbox_w": rf.bbox[2],
                "bbox_h": rf.bbox[3],
                "frontality": round(rf.frontality, 4),
                "detection_score": round(rf.detection_score, 4),
                "frame_brightness": round(brightness, 2),
                "matched_user_id": matched_id,
                "matched_name": matched_name,
                "similarity": similarity,
                "margin": margin,
                "sample_rate": settings.AI_REJECTION_SAMPLE_RATE,
            }
        )
    insert_rejected_faces(rows)


# ── New-track gate, shadow mode (RPT-6 14.2) ───────────────────────────────────
# ByteTrack's new_track_thresh would stop a detection below the cut from opening a track. Nothing is
# gated here: every expired track's highest detection score is counted, split by whether the track
# named anyone, so the cost (visits lost) and the gain (empty tracks avoided) of any cut can be read
# off later. Visits also carry det_max in event_metrics.
GATE_BUCKETS = 20  # 0.05 wide
_TASHKENT_TZ = timezone(timedelta(hours=5))
_gate_hist: dict[str, list[int]] = {"recognized": [0] * GATE_BUCKETS, "empty": [0] * GATE_BUCKETS}
_gate_flushed = 0.0
GATE_FLUSH_S = 300.0


def _gate_shadow(expired: list[STrack]) -> None:
    global _gate_flushed  # noqa: PLW0603
    for t in expired:
        b = min(GATE_BUCKETS - 1, int(max(0.0, t.det_max) * GATE_BUCKETS))
        _gate_hist["recognized" if t.recognized else "empty"][b] += 1
    now = _time.monotonic()
    if now - _gate_flushed >= GATE_FLUSH_S and any(sum(v) for v in _gate_hist.values()):
        _gate_flushed = now
        _flush_gate_hist()


def _flush_gate_hist() -> None:
    """Add the in-memory counts to today's app_state record and start counting from zero."""
    key = "track_gate:" + datetime.now(UTC).astimezone(_TASHKENT_TZ).strftime("%Y-%m-%d")
    try:
        day = json.loads(get_app_state(key) or "{}")
        for kind, counts in _gate_hist.items():
            day[kind] = [
                a + b for a, b in zip(day.get(kind, [0] * GATE_BUCKETS), counts, strict=True)
            ]
        set_app_state(key, json.dumps(day))
        for counts in _gate_hist.values():
            counts[:] = [0] * GATE_BUCKETS
    except Exception:
        logger.exception("track gate counters not saved")


def _review_metrics(track: STrack, event_id: str) -> dict[str, Any]:
    """Flatten a finished track into one accuracy-review metrics row."""
    bbox = track.best_bbox or (None, None, None, None)
    face_px = min(bbox[2], bbox[3]) if bbox[2] is not None and bbox[3] is not None else None
    return {
        "event_id": event_id,
        "bbox_x": bbox[0],
        "bbox_y": bbox[1],
        "bbox_w": bbox[2],
        "bbox_h": bbox[3],
        "face_px": face_px,
        "frontality": round(track.best_frontality, 4),
        "detection_score": round(track.best_det_score, 4),
        "similarity": round(track.best_sim, 4),
        "margin": round(track.best_margin, 4) if track.best_margin is not None else None,
        "track_frames": track.hits,
        "track_seconds": round(track.last_update_ts - track.first_seen_ts, 2),
        "recognized_frames": track.recognized_frames,
        "sim_min": round(track.sim_min, 4) if track.sim_min is not None else None,
        "sim_max": round(track.sim_max, 4) if track.sim_max is not None else None,
        "sim_avg": (
            round(track.sim_sum / track.recognized_frames, 4) if track.recognized_frames else None
        ),
        "faces_in_frame": track.best_faces_in_frame,
        "frame_brightness": round(track.best_frame_brightness, 2),
        "snapshot_path": track.snapshot_url,
        "votes": track.votes[track.user_id]["n"] if track.user_id in track.votes else None,
        "vote_users": len(track.votes),
        "first_user_id": track.first_user_id,
        "det_max": round(track.det_max, 4),
    }


def _events_from_expired(expired_tracks: list[STrack], camera_id: int) -> list[dict[str, Any]]:
    """Batch DB insert for expired recognized tracks, return event dicts."""
    settings = get_settings()
    dedupe_s = settings.AI_DEDUPE_WINDOW_SECONDS
    _gate_shadow(expired_tracks)
    recognized = []
    for t in expired_tracks:
        if not t.recognized or t.user_id is None:
            continue
        votes = t.votes[t.user_id]["n"] if t.user_id in t.votes else t.recognized_frames
        if votes < settings.AI_MIN_VOTE_FRAMES:
            logger.bind(user_id=t.user_id, camera_id=camera_id, votes=votes).info(
                "visit dropped — too few frames named the winner"
            )
            continue
        recognized.append(t)
    if not recognized:
        return []

    seen_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Batch insert all events in one DB transaction (SAS-09)
    batch: list[dict[str, Any]] = []
    inserted_tracks: list[STrack] = []
    seen_in_batch: set[int] = set()  # batch-level user dedup (prevents intra-batch race)
    for t in recognized:
        if t.user_id is None:
            continue
        # A. Batch-level: same user already queued in this batch — skip.
        if t.user_id in seen_in_batch:
            logger.bind(user_id=t.user_id, camera_id=camera_id).debug(
                "visit deduped — already in this batch"
            )
            continue
        # B. In-memory cross-batch cache — no DB roundtrip, no commit race.
        if _seen_recently(t.user_id, camera_id, dedupe_s):
            logger.bind(user_id=t.user_id, camera_id=camera_id).debug(
                "visit deduped — recent in-memory event", window_s=dedupe_s
            )
            continue
        # Fallback: DB check (covers process restarts where memory was cleared).
        if exists_recent_event(t.user_id, camera_id, dedupe_s):
            logger.bind(user_id=t.user_id, camera_id=camera_id).debug(
                "visit deduped — recent DB event exists", window_s=dedupe_s
            )
            continue
        seen_in_batch.add(t.user_id)
        _mark_seen(t.user_id, camera_id)
        snapshot_url = None
        if t.best_frame is not None and t.user_id is not None:
            snapshot_url = _snap.save(t.best_frame, t.user_id, camera_id)
            t.best_frame = None  # free memory immediately
        t.snapshot_url = snapshot_url  # carry to event dict
        batch.append(
            {
                "user_id": t.user_id,
                "sammu_user_id": t.sammu_user_id,
                "full_name": t.full_name,
                "role": t.role,
                "camera_id": camera_id,
                "confidence": t.confidence,
                "snapshot_url": snapshot_url,
                "local_only": t.local_only,
            }
        )
        inserted_tracks.append(t)
    if not batch:
        return []
    results = insert_recognition_events_batch(batch, seen_at)

    insert_event_review_data(
        [
            {
                "metrics": _review_metrics(track, str(event_id)),
                "candidates": track.best_candidates,
            }
            for track, (event_id, _outbox_id) in zip(inserted_tracks, results, strict=True)
        ]
    )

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
                "snapshot_url": track.snapshot_url,
                # Carried so the upload path can re-draw the label that is no
                # longer burned into the stored file.
                "metrics": {"bbox": track.best_bbox},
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


def _resolve_snapshot_path(snapshot_url: str | None) -> Path | None:
    """Convert /storage/snapshots/... URL to absolute local file path."""
    if not snapshot_url:
        return None
    prefix = "/storage/snapshots/"
    if not snapshot_url.startswith(prefix):
        return None
    relative = snapshot_url[len(prefix) :]
    return Path(get_settings().STORAGE_LOCAL_PATH).resolve() / relative


def _render_annotated_copy(source: Path, event: dict[str, Any]) -> Path | None:
    """Write a labelled copy of a stored capture next to it, for upload only.

    HEMIS has always received a photo with the box and name burned in, so that
    is preserved — but the stored file itself stays clean for blind review. The
    caller deletes the copy once it has been sent.
    """
    try:
        frame = cv2.imread(str(source))
        if frame is None:  # pragma: no cover
            return None  # pragma: no cover
        data = event.get("data") or {}
        metrics = event.get("metrics") or {}
        bbox = metrics.get("bbox")
        out = SnapshotManager.annotate(
            frame,
            int(event["camera_id"]),
            bbox,
            data.get("full_name"),
            event.get("confidence"),
        )
        target = source.with_name(f".upload-{source.name}")
        cv2.imwrite(str(target), out, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return target
    except Exception:  # pragma: no cover
        logger.exception("failed to render annotated copy")  # pragma: no cover
        return None  # pragma: no cover


async def _upload_snapshot(event: dict[str, Any], token: str, visit_id: int) -> None:
    """Send the visit photo to sammu.uz, keeping the clean local original."""
    from infrastructure.yii2.visit_sync import push_photo_async

    settings = get_settings()
    photo_path = _resolve_snapshot_path(event["snapshot_url"])
    if not photo_path or not photo_path.exists():
        return

    upload_path = _render_annotated_copy(photo_path, event) or photo_path
    try:
        photo_ok, result = await push_photo_async(
            url=settings.YII2_API_BASE_URL,
            token=token,
            visit_id=visit_id,
            camera_id=event["camera_id"],
            photo_path=upload_path,
        )
    finally:
        if upload_path != photo_path:
            upload_path.unlink(missing_ok=True)

    if photo_ok:
        # The original is deliberately NOT deleted any more: the accuracy review
        # needs the image, and retention now ages it out instead.
        logger.bind(visit_id=visit_id, photo_url=result).info("photo uploaded to sammu.uz")
    else:
        logger.warning("photo upload failed", error=result[:120])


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

    raw_vt = event.get("visit_type")
    form = build_visit_form(
        sammu_user_id=event["sammu_user_id"],
        camera_id=event["camera_id"],
        seen_at=event.get("seen_at"),
        visit_type=int(raw_vt) if raw_vt is not None else None,
        confidence=event.get("confidence"),
    )
    ok, msg, _status, visit_id = await push_visit_async(
        url=settings.YII2_API_BASE_URL,
        params=visit_api_params(token),
        form=form,
        idempotency_key=event["outbox_id"],
    )
    if ok:
        mark_synced([outbox_id])
        logger.bind(user_id=event["sammu_user_id"]).info("visit pushed to sammu.uz")

        if visit_id and event.get("snapshot_url"):
            await _upload_snapshot(event, token, visit_id)
    else:
        mark_failed([outbox_id], msg)
        if "network" in msg:
            logger.warning("sammu.uz push failed, will retry", error=msg[:120])


# ── Main async loop ────────────────────────────────────────────────────────────


def ai_worker_loop(
    frame_queue: _queue.Queue,
    shutdown: asyncio.Event,
    loop: asyncio.AbstractEventLoop,
) -> None:
    """Dedicated AI thread — processes frames directly, schedules async callbacks on loop."""
    logger.info("AI worker started")
    try:
        while not shutdown.is_set():
            try:
                camera_id, frame = frame_queue.get(timeout=1.0)
            except _queue.Empty:
                continue

            try:
                events = _process_frame(camera_id, frame)
                health.inference_ok()

                for event in events:
                    if event.get("outbox_id") and not loop.is_closed():
                        asyncio.run_coroutine_threadsafe(_push_to_sammu_now(event), loop)
            except Exception as exc:
                health.inference_failed(exc)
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
