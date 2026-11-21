"""Tests for FaceByteTracker (supervision.ByteTrack wrapper with face embeddings)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.face_byte_tracker import FaceByteTracker, Track  # noqa: E402
from pipeline.face_pipeline import BBox, FaceDetection  # noqa: E402


def _make_face(
    x: int, y: int, w: int, h: int,
    score: float = 0.9,
    embedding: np.ndarray | None = None,
) -> FaceDetection:
    if embedding is None:
        embedding = np.random.RandomState(seed=x * 31 + y).randn(512).astype(np.float32)
        embedding /= np.linalg.norm(embedding)
    return FaceDetection(
        bbox=BBox(x=x, y=y, w=w, h=h),
        landmarks=None,
        detection_score=score,
        embedding=embedding,
    )


class TestBasicTracking:
    def test_first_detection_creates_track(self) -> None:
        tracker = FaceByteTracker()
        face = _make_face(100, 100, 200, 200)
        # ByteTrack needs minimum_consecutive_frames=1 default — first call may
        # produce a track immediately, OR after the second call. We just check
        # that by the second frame, a track exists.
        tracker.update([face])
        results = tracker.update([face])
        assert len(results) >= 1
        track, det = results[0]
        assert track.track_id >= 1
        assert det.bbox.x == 100

    def test_id_persists_across_frames(self) -> None:
        tracker = FaceByteTracker()
        face1 = _make_face(100, 100, 200, 200)
        tracker.update([face1])
        results = tracker.update([face1])
        first_id = results[0][0].track_id
        # Drift slightly — IoU still huge
        face2 = _make_face(105, 102, 200, 200)
        results2 = tracker.update([face2])
        assert results2[0][0].track_id == first_id, "ID should be stable across small motion"

    def test_two_distant_faces_get_different_ids(self) -> None:
        tracker = FaceByteTracker()
        a = _make_face(50, 50, 100, 100)
        b = _make_face(800, 600, 100, 100)
        tracker.update([a, b])
        results = tracker.update([a, b])
        ids = sorted({t.track_id for t, _ in results})
        assert len(ids) == 2, "Distant faces must get distinct IDs"


class TestEvidenceAccumulation:
    def test_embeddings_collected_per_track(self) -> None:
        tracker = FaceByteTracker()
        face = _make_face(100, 100, 200, 200)
        # Spam many frames of the same track
        tracker.update([face])
        for _ in range(10):
            tracker.update([face])
        assert any(len(t.embeddings) >= 10 for t in tracker.active_tracks()), \
            "Track should accumulate embeddings across frames"

    def test_aggregate_embedding_l2_normalized(self) -> None:
        tracker = FaceByteTracker()
        emb1 = np.random.RandomState(0).randn(512).astype(np.float32)
        emb1 /= np.linalg.norm(emb1)
        emb2 = np.random.RandomState(1).randn(512).astype(np.float32)
        emb2 /= np.linalg.norm(emb2)
        tracker.update([_make_face(100, 100, 200, 200, embedding=emb1)])
        for _ in range(5):
            tracker.update([_make_face(100, 100, 200, 200, embedding=emb2)])
        track = next(iter(tracker.active_tracks()))
        avg = track.aggregate_embedding()
        assert avg is not None
        assert avg.shape == (512,)
        assert abs(float(np.linalg.norm(avg)) - 1.0) < 1e-5

    def test_aggregate_returns_none_if_no_embeddings(self) -> None:
        track = Track(track_id=1, bbox=BBox(0, 0, 10, 10))
        assert track.aggregate_embedding() is None


class TestOcclusion:
    def test_track_survives_brief_disappearance(self) -> None:
        tracker = FaceByteTracker(lost_track_buffer=30, frame_rate=25)
        face = _make_face(100, 100, 200, 200)
        tracker.update([face])
        results = tracker.update([face])
        original_id = results[0][0].track_id

        # 5 frames of no detections (1/5 second of occlusion)
        for _ in range(5):
            tracker.update([])

        # Face reappears in roughly same place
        results = tracker.update([_make_face(102, 100, 200, 200)])
        assert results[0][0].track_id == original_id, \
            "Track ID should be re-acquired after brief occlusion"


class TestReset:
    def test_reset_clears_tracks(self) -> None:
        tracker = FaceByteTracker()
        tracker.update([_make_face(100, 100, 200, 200)])
        tracker.update([_make_face(100, 100, 200, 200)])
        assert len(tracker.active_tracks()) >= 1
        tracker.reset()
        assert len(tracker.active_tracks()) == 0


class TestEmptyInput:
    def test_no_detections_returns_empty(self) -> None:
        tracker = FaceByteTracker()
        assert tracker.update([]) == []

    def test_no_detections_does_not_crash_after_tracking(self) -> None:
        tracker = FaceByteTracker()
        tracker.update([_make_face(100, 100, 200, 200)])
        # Should not raise
        result = tracker.update([])
        assert result == []
