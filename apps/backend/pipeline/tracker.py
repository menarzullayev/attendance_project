"""Simple IoU-based face tracker.

Assigns stable IDs to faces across frames; recognition only runs on new IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic

from .detector import BBox, FaceDetection


@dataclass
class Track:
    """A persistent face track across frames."""

    track_id: int
    bbox: BBox
    last_seen: float = field(default_factory=monotonic)
    recognized: bool = False
    user_id: int | None = None


class SimpleTracker:
    """IoU-based greedy tracker.

    For production, swap with BYTETrack (SAS-T-0230).
    """

    def __init__(self, iou_threshold: float = 0.4, max_age_seconds: float = 2.0) -> None:
        self.iou_threshold = iou_threshold
        self.max_age_seconds = max_age_seconds
        self._tracks: dict[int, Track] = {}
        self._next_id = 1

    @staticmethod
    def _iou(a: BBox, b: BBox) -> float:
        ax2, ay2 = a.x + a.w, a.y + a.h
        bx2, by2 = b.x + b.w, b.y + b.h
        ix1 = max(a.x, b.x)
        iy1 = max(a.y, b.y)
        ix2 = min(ax2, bx2)
        iy2 = min(ay2, by2)
        iw = max(0, ix2 - ix1)
        ih = max(0, iy2 - iy1)
        intersection = iw * ih
        union = a.w * a.h + b.w * b.h - intersection
        return intersection / union if union > 0 else 0.0

    def update(self, detections: list[FaceDetection]) -> list[tuple[Track, FaceDetection]]:
        """Match detections to existing tracks; return paired (track, detection)."""
        now = monotonic()
        # Prune stale
        self._tracks = {
            tid: t for tid, t in self._tracks.items()
            if now - t.last_seen < self.max_age_seconds
        }

        unmatched_dets = list(range(len(detections)))
        matched: list[tuple[Track, FaceDetection]] = []

        for tid, track in list(self._tracks.items()):
            best_iou = 0.0
            best_idx = -1
            for i in unmatched_dets:
                iou = self._iou(track.bbox, detections[i].bbox)
                if iou > best_iou:
                    best_iou = iou
                    best_idx = i

            if best_iou >= self.iou_threshold and best_idx >= 0:
                det = detections[best_idx]
                track.bbox = det.bbox
                track.last_seen = now
                matched.append((track, det))
                unmatched_dets.remove(best_idx)

        # Create new tracks for unmatched
        for i in unmatched_dets:
            track = Track(track_id=self._next_id, bbox=detections[i].bbox)
            self._next_id += 1
            self._tracks[track.track_id] = track
            matched.append((track, detections[i]))

        return matched
