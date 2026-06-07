"""BYTETracker unit tests — pure numpy, no DB or GPU required.

Tests the tracker lifecycle that drives when attendance events are emitted:
  - Tracks must reach min_hits before being confirmed (prevents spurious events)
  - Confirmed tracks must exceed max_lost before expiry (triggers DB insert)
  - Recognition fields set on a track survive into the expired list
"""
from __future__ import annotations

import numpy as np
import pytest

from pipeline.bytetrack import BYTETracker, STrack, _iou_matrix


def _box(x: int = 100, y: int = 100, w: int = 80, h: int = 80) -> tuple[int, int, int, int]:
    return (x, y, w, h)


class TestBYTETrackerLifecycle:
    def test_new_track_is_tentative_not_expired(self) -> None:
        """A single-frame detection must NOT appear in expired — no false events."""
        tr = BYTETracker(max_lost=2, min_hits=3)
        active, expired = tr.update([_box()])
        assert len(active) == 1
        assert expired == []

    def test_confirms_after_min_hits_frames(self) -> None:
        """After min_hits consecutive appearances the track moves to confirmed."""
        tr = BYTETracker(max_lost=5, min_hits=3)
        for _ in range(3):
            tr.update([_box()])
        assert len(tr._confirmed) == 1
        assert len(tr._tentative) == 0

    def test_expires_after_max_lost_plus_one_missing_frames(self) -> None:
        """A confirmed track must expire after max_lost+1 empty frames."""
        tr = BYTETracker(max_lost=2, min_hits=2)

        # Confirm the track (2 frames)
        for _ in range(2):
            tr.update([_box()])
        assert len(tr._confirmed) == 1

        # Drain with empty frames until expiry
        expired_seen: list[STrack] = []
        for _ in range(3):  # max_lost=2 → expires on 3rd empty frame
            _, expired = tr.update([])
            expired_seen.extend(expired)

        assert len(expired_seen) == 1

    def test_recognition_fields_survive_into_expired_list(self) -> None:
        """Recognition fields written to a confirmed track must appear on the
        expired track so _events_from_expired can read them."""
        tr = BYTETracker(max_lost=2, min_hits=2)

        for _ in range(2):
            tr.update([_box()])

        track = tr._confirmed[0]
        track.user_id       = 42
        track.sammu_user_id = 9900
        track.full_name     = "Ali Vali"
        track.role          = "student"
        track.confidence    = 0.87
        track.recognized    = True
        track.local_only    = False

        expired_all: list[STrack] = []
        for _ in range(3):
            _, exp = tr.update([])
            expired_all.extend(exp)

        assert len(expired_all) == 1
        t = expired_all[0]
        assert t.user_id       == 42
        assert t.sammu_user_id == 9900
        assert t.full_name     == "Ali Vali"
        assert t.confidence    == pytest.approx(0.87)
        assert t.recognized    is True
        assert t.local_only    is False

    def test_tentative_track_never_confirmed_does_not_appear_in_expired(self) -> None:
        """A track that disappears before reaching min_hits must be silently dropped,
        never added to expired (no phantom DB insert)."""
        tr = BYTETracker(max_lost=2, min_hits=5)

        tr.update([_box()])  # hits=1, tentative

        for _ in range(5):
            _, expired = tr.update([])
            assert expired == [], "tentative track must not appear in expired"

    def test_two_tracks_expire_independently(self) -> None:
        """When one face disappears the other keeps tracking without interruption."""
        tr = BYTETracker(max_lost=2, min_hits=2)
        box_a = _box(100, 100, 80, 80)
        box_b = _box(500, 100, 80, 80)  # far from A → no IoU overlap

        for _ in range(2):
            tr.update([box_a, box_b])
        assert len(tr._confirmed) == 2

        # Only A keeps appearing; B vanishes
        expired_all: list[STrack] = []
        for _ in range(3):
            _, exp = tr.update([box_a])
            expired_all.extend(exp)

        assert len(expired_all) == 1
        # B started at x=500, so its Kalman position should be near 500
        exp_x = expired_all[0].bbox[0]
        assert exp_x > 300, f"B (x≈500) expired with unexpected bbox x={exp_x}"

    def test_kalman_position_stays_near_last_known_bbox(self) -> None:
        """After the track loses detection, Kalman prediction keeps position
        near the last known bbox (velocity ≈ 0 in our test scenario)."""
        tr = BYTETracker(max_lost=10, min_hits=2)

        for _ in range(2):
            tr.update([_box(100, 100, 80, 80)])

        # 3 missing frames — Kalman predicts
        for _ in range(3):
            tr.update([])

        track = tr._confirmed[0]
        x, y, w, h = track.bbox
        assert 60 < x < 160, f"Kalman x drifted too far: {x}"
        assert 60 < y < 160, f"Kalman y drifted too far: {y}"

    def test_confirmed_count_does_not_grow_on_stable_detection(self) -> None:
        """Same single detection over many frames must not spawn extra tracks."""
        tr = BYTETracker(max_lost=5, min_hits=2)
        for _ in range(10):
            tr.update([_box()])
        assert len(tr._confirmed) == 1
        assert len(tr._tentative) == 0


class TestIoUMatrix:
    def test_identical_boxes_iou_is_one(self) -> None:
        box = np.array([[100, 100, 80, 80]], dtype=np.float32)
        iou = _iou_matrix(box, box)
        assert abs(iou[0, 0] - 1.0) < 1e-5

    def test_non_overlapping_boxes_iou_is_zero(self) -> None:
        a = np.array([[100, 100, 80, 80]], dtype=np.float32)
        b = np.array([[500, 100, 80, 80]], dtype=np.float32)
        iou = _iou_matrix(a, b)
        assert iou[0, 0] == pytest.approx(0.0)

    def test_empty_detections_returns_zero_matrix(self) -> None:
        empty = np.zeros((0, 4), dtype=np.float32)
        trks  = np.array([[100, 100, 80, 80]], dtype=np.float32)
        iou = _iou_matrix(empty, trks)
        assert iou.shape == (0, 1)

    def test_half_overlap(self) -> None:
        """Two boxes where one overlaps the other by 50% of the smaller one."""
        a = np.array([[0, 0, 100, 100]], dtype=np.float32)
        b = np.array([[50, 0, 100, 100]], dtype=np.float32)
        iou = _iou_matrix(a, b)
        # intersection = 50×100 = 5000, union = 10000+10000-5000 = 15000
        assert abs(iou[0, 0] - 5000 / 15000) < 1e-4
