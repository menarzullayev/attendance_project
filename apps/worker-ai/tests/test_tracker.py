"""SimpleTracker unit tests."""

from __future__ import annotations

import time

from pipeline.detector import BBox, FaceDetection
from pipeline.tracker import SimpleTracker


def _det(x: int, y: int, w: int = 50, h: int = 60) -> FaceDetection:
    return FaceDetection(
        bbox=BBox(x=x, y=y, w=w, h=h),
        landmarks=None,
        detection_score=0.99,
    )


class TestSimpleTracker:
    def test_new_detection_creates_track(self) -> None:
        t = SimpleTracker()
        result = t.update([_det(10, 10)])
        assert len(result) == 1
        track, _ = result[0]
        assert track.track_id == 1

    def test_iou_matches_existing_track(self) -> None:
        t = SimpleTracker()
        t.update([_det(10, 10, 50, 50)])
        # Slight movement → same track
        result = t.update([_det(15, 12, 50, 50)])
        track, _ = result[0]
        assert track.track_id == 1

    def test_far_away_detection_new_track(self) -> None:
        t = SimpleTracker()
        t.update([_det(10, 10, 30, 30)])
        result = t.update([_det(500, 500, 30, 30)])
        track, _ = result[0]
        assert track.track_id == 2

    def test_multiple_simultaneous_tracks(self) -> None:
        t = SimpleTracker()
        result = t.update([_det(10, 10), _det(300, 300)])
        assert len(result) == 2
        ids = {tr.track_id for tr, _ in result}
        assert ids == {1, 2}

    def test_stale_tracks_pruned(self) -> None:
        t = SimpleTracker(max_age_seconds=0.05)
        t.update([_det(10, 10)])
        time.sleep(0.1)
        # New detection should get a new ID since the old one expired
        result = t.update([_det(10, 10)])
        track, _ = result[0]
        assert track.track_id == 2
