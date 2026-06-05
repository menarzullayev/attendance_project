"""Face-aware ByteTrack wrapper.

Wraps `supervision.ByteTrack` and adds face-specific extras that aren't in
the upstream library:

  - **Embedding accumulation per track**: every matched detection contributes
    its 512-D ArcFace embedding into `Track.embeddings`. When the track ends
    (or is queried), multi-frame voting / averaging can run against the
    accumulated history.
  - **FaceDetection → supervision.Detections** conversion (lossless round-trip).
  - **Stable Track dataclass** that the rest of the pipeline already uses
    (`tracker.SimpleTracker`'s `Track` shape preserved).

Multi-frame voting is intentionally NOT done here — that is the next layer's
responsibility (`scripts/recognize_from_camera.py` or a dedicated resolver).
This module's job is just to keep stable track IDs and accumulate evidence.

See [ADR-012](../../docs/ADR/012-supervision-bytetrack.md) for the rationale.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic

import numpy as np
import numpy.typing as npt
import supervision as sv  # type: ignore[import-untyped]

from .face_pipeline import BBox, FaceDetection


@dataclass
class Track:
    """Persistent face track across frames, with per-frame embedding history."""

    track_id: int
    bbox: BBox
    last_seen: float = field(default_factory=monotonic)

    # Identification state (filled by an external resolver after voting)
    recognized: bool = False
    user_id: int | None = None
    full_name: str | None = None

    # Multi-frame evidence: each matched frame appends here
    embeddings: list[npt.NDArray[np.float32]] = field(default_factory=list)
    detection_scores: list[float] = field(default_factory=list)
    frame_count: int = 0

    def aggregate_embedding(self) -> npt.NDArray[np.float32] | None:
        """Mean L2-normalised embedding across the track's history.

        Returns None if no embeddings were accumulated. Used by the multi-frame
        voting step before pgvector ANN search.
        """
        if not self.embeddings:
            return None
        stacked = np.stack(self.embeddings, axis=0)
        avg = stacked.mean(axis=0)
        norm = float(np.linalg.norm(avg))
        if norm > 0:
            avg = avg / norm
        return avg.astype(np.float32)


class FaceByteTracker:
    """Face tracker built on `supervision.ByteTrack`.

    Args:
        track_activation_threshold: minimum detection score to spawn a new
            track. Lower-score detections can still match existing tracks
            (ByteTrack's two-stage association). 0.25 matches the upstream
            default and works well for our YOLO + 2d106 pipeline.
        lost_track_buffer: how many frames a track survives without a match
            before being killed. At 25 fps, 30 ≈ 1.2 s — enough to ride out
            brief occlusions (someone turning their head, walking behind a
            colleague) without spawning a new ID.
        minimum_matching_threshold: IoU floor to consider a candidate
            association valid. The upstream default is 0.8.
        frame_rate: used internally to convert `lost_track_buffer` to real
            time; set to the camera's FPS (default 25 for our office cam).
    """

    def __init__(
        self,
        *,
        track_activation_threshold: float = 0.25,
        lost_track_buffer: int = 30,
        minimum_matching_threshold: float = 0.8,
        frame_rate: int = 25,
    ) -> None:
        self._bt = sv.ByteTrack(
            track_activation_threshold=track_activation_threshold,
            lost_track_buffer=lost_track_buffer,
            minimum_matching_threshold=minimum_matching_threshold,
            frame_rate=frame_rate,
        )
        self._tracks: dict[int, Track] = {}

    @staticmethod
    def _to_sv_detections(detections: list[FaceDetection]) -> sv.Detections:
        if not detections:
            return sv.Detections.empty()
        xyxy = np.array(
            [
                [d.bbox.x, d.bbox.y, d.bbox.x + d.bbox.w, d.bbox.y + d.bbox.h]
                for d in detections
            ],
            dtype=np.float32,
        )
        conf = np.array([d.detection_score for d in detections], dtype=np.float32)
        cls = np.zeros(len(detections), dtype=int)  # all class 0 = face
        return sv.Detections(xyxy=xyxy, confidence=conf, class_id=cls)

    def update(
        self, detections: list[FaceDetection]
    ) -> list[tuple[Track, FaceDetection]]:
        """Match detections to tracks via ByteTrack; accumulate per-track evidence.

        Returns:
            List of (Track, FaceDetection) pairs for every detection that ended
            up matched to a track. Unmatched low-confidence detections that
            ByteTrack discards are NOT returned.
        """
        sv_det = self._to_sv_detections(detections)
        tracked = self._bt.update_with_detections(sv_det)

        now = monotonic()
        results: list[tuple[Track, FaceDetection]] = []

        if tracked.tracker_id is None or len(tracked) == 0:
            self._gc_lost_tracks(now)
            return results

        # ByteTrack output preserves order of inputs that survived. Walk the
        # tracked detections; match each one back to the original
        # FaceDetection via xyxy equality (no IDs in the input).
        for i, tid_arr in enumerate(tracked.tracker_id):
            tid = int(tid_arr)
            xyxy = tracked.xyxy[i]
            score = float(tracked.confidence[i]) if tracked.confidence is not None else 0.0
            face_det = self._find_matching_face(detections, xyxy)
            if face_det is None:
                continue

            x1, y1, x2, y2 = (int(v) for v in xyxy)
            track = self._tracks.get(tid)
            if track is None:
                track = Track(
                    track_id=tid,
                    bbox=BBox(x=x1, y=y1, w=x2 - x1, h=y2 - y1),
                )
                self._tracks[tid] = track

            # Per-frame evidence accumulation
            track.bbox = BBox(x=x1, y=y1, w=x2 - x1, h=y2 - y1)
            track.last_seen = now
            track.frame_count += 1
            track.detection_scores.append(score)
            if face_det.embedding is not None:
                track.embeddings.append(face_det.embedding)

            results.append((track, face_det))

        self._gc_lost_tracks(now)
        return results

    @staticmethod
    def _find_matching_face(
        detections: list[FaceDetection], xyxy: np.ndarray
    ) -> FaceDetection | None:
        """Find the original FaceDetection matching a tracked xyxy (±1 px)."""
        target = (xyxy[0], xyxy[1], xyxy[2], xyxy[3])
        for d in detections:
            x1, y1 = float(d.bbox.x), float(d.bbox.y)
            x2, y2 = x1 + d.bbox.w, y1 + d.bbox.h
            if (
                abs(x1 - target[0]) <= 1
                and abs(y1 - target[1]) <= 1
                and abs(x2 - target[2]) <= 1
                and abs(y2 - target[3]) <= 1
            ):
                return d
        return None

    def _gc_lost_tracks(self, now: float, max_age_seconds: float = 5.0) -> None:
        """Remove tracks that ByteTrack has dropped from its internal state.

        ByteTrack's lost_track_buffer is in frames, not seconds. We layer a
        wall-clock sweep on top so that a paused / slow pipeline doesn't keep
        zombie tracks alive.
        """
        stale = [
            tid for tid, t in self._tracks.items()
            if now - t.last_seen > max_age_seconds
        ]
        for tid in stale:
            del self._tracks[tid]

    def active_tracks(self) -> list[Track]:
        return list(self._tracks.values())

    def reset(self) -> None:
        self._bt.reset()
        self._tracks.clear()
