"""Unit tests — ai_worker gates, SnapshotManager, _push_to_sammu_now, loop."""

from __future__ import annotations

import asyncio
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")


def _fake_frame(h: int = 100, w: int = 100) -> np.ndarray:
    return np.zeros((h, w, 3), dtype=np.uint8)


def _fake_jpeg(h: int = 100, w: int = 100) -> bytes:
    img = np.zeros((h, w, 3), dtype=np.uint8)
    _, enc = cv2.imencode(".jpg", img)
    return bytes(enc)


# ── Tracker helpers ────────────────────────────────────────────────────────────


class TestTrackerHelpers:
    def test_cleanup_stale_trackers_removes_old(self) -> None:
        from workers.ai_worker import (
            _TRACKER_TTL_S,
            _cleanup_stale_trackers,
            _tracker_last_active,
            _trackers,
        )

        cam_id = 9991
        _trackers[cam_id] = MagicMock()
        _tracker_last_active[cam_id] = time.monotonic() - _TRACKER_TTL_S - 10
        _cleanup_stale_trackers()
        assert cam_id not in _trackers

    def test_cleanup_stale_keeps_fresh(self) -> None:
        from workers.ai_worker import _cleanup_stale_trackers, _tracker_last_active, _trackers

        cam_id = 9992
        fake = MagicMock()
        _trackers[cam_id] = fake
        _tracker_last_active[cam_id] = time.monotonic()
        _cleanup_stale_trackers()
        assert _trackers.get(cam_id) is fake
        _trackers.pop(cam_id, None)
        _tracker_last_active.pop(cam_id, None)

    def test_get_tracker_creates_new(self) -> None:
        from workers.ai_worker import _get_tracker, _trackers

        cam_id = 9993
        _trackers.pop(cam_id, None)
        t = _get_tracker(cam_id)
        assert t is not None
        _trackers.pop(cam_id, None)


# ── Pipeline singleton ─────────────────────────────────────────────────────────


class TestPipelineSingleton:
    def test_get_pipeline_returns_instance(self) -> None:
        from workers.ai_worker import _get_pipeline, _pipeline_instance

        mock_pipe = MagicMock()
        with patch("workers.ai_worker._pipeline_instance", mock_pipe):
            result = _get_pipeline()
            assert result is mock_pipe

    def test_get_pipeline_creates_if_none(self) -> None:
        import workers.ai_worker as aw

        original = aw._pipeline_instance
        aw._pipeline_instance = None
        try:
            mock_pipe = MagicMock()
            mock_pipe.warmup = MagicMock()
            with patch("workers.ai_worker.FacePipeline", return_value=mock_pipe):
                result = aw._get_pipeline()
                assert result is mock_pipe
                mock_pipe.warmup.assert_called_once()
        finally:
            aw._pipeline_instance = original


# ── SnapshotManager ────────────────────────────────────────────────────────────


class TestSnapshotManager:
    def test_save_returns_none_when_disabled(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("SAVE_SNAPSHOTS", "false")
        monkeypatch.setenv("STORAGE_LOCAL_PATH", str(tmp_path))
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        result = snap.save(_fake_frame(), user_id=1, camera_id=1)
        assert result is None
        get_settings.cache_clear()

    def test_save_creates_file_and_returns_url(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setenv("SAVE_SNAPSHOTS", "true")
        monkeypatch.setenv("STORAGE_LOCAL_PATH", str(tmp_path))
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        result = snap.save(_fake_frame(200, 200), user_id=42, camera_id=1)
        assert result is not None
        assert "/storage/snapshots/" in result
        get_settings.cache_clear()

    def test_enforce_retention_skips_when_zero(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        (tmp_path / "x.jpg").write_bytes(b"data")
        snap.enforce_retention(tmp_path, retention_days=0)
        assert (tmp_path / "x.jpg").exists()

    def test_enforce_retention_skips_when_not_due(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        snap._last_purge = time.monotonic()  # just ran
        old = tmp_path / "old.jpg"
        old.write_bytes(b"x")
        os.utime(str(old), (time.time() - 100 * 86400, time.time() - 100 * 86400))
        snap.enforce_retention(tmp_path, retention_days=30)
        assert old.exists()  # purge throttled

    def test_enforce_retention_removes_old_files(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        snap._last_purge = float("-inf")  # force purge regardless of system uptime
        old = tmp_path / "old.jpg"
        old.write_bytes(b"x")
        old_mtime = time.time() - 60 * 86400  # 60 days ago
        os.utime(str(old), (old_mtime, old_mtime))
        snap.enforce_retention(tmp_path, retention_days=30)
        assert not old.exists()

    def test_enforce_cap_removes_oldest_when_over(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        for i in range(5):
            f = tmp_path / f"{i}.jpg"
            f.write_bytes(b"x")
            os.utime(str(f), (time.time() + i, time.time() + i))
        # a runner booted seconds ago has monotonic() near 0: the first check must still run
        with patch("workers.ai_worker._time.monotonic", return_value=5.0):
            snap.enforce_cap(tmp_path, cap=3)
        assert sorted(p.name for p in tmp_path.glob("*.jpg")) == ["2.jpg", "3.jpg", "4.jpg"]

    def test_enforce_retention_runs_first_purge_right_after_boot(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        old = tmp_path / "old.jpg"
        old.write_bytes(b"x")
        os.utime(str(old), (time.time() - 60 * 86400, time.time() - 60 * 86400))
        with patch("workers.ai_worker._time.monotonic", return_value=5.0):
            snap.enforce_retention(tmp_path, retention_days=30)
        assert not old.exists()

    def test_enforce_retention_removes_only_empty_old_day_dirs(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        snap._last_purge = float("-inf")
        old_mtime = time.time() - 60 * 86400
        (tmp_path / "2026-01-01" / "cam-1").mkdir(parents=True)  # old, empty -> removed
        expired = tmp_path / "2026-01-02" / "cam-1" / "a.jpg"  # old file -> purged, then dir
        expired.parent.mkdir(parents=True)
        expired.write_bytes(b"x")
        os.utime(str(expired), (old_mtime, old_mtime))
        kept = tmp_path / "2026-01-03" / "cam-1" / "b.jpg"  # old dir, fresh file -> kept
        kept.parent.mkdir(parents=True)
        kept.write_bytes(b"x")
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        (tmp_path / today / "cam-1").mkdir(parents=True)  # recent, empty -> kept
        (tmp_path / "notes").mkdir()  # not a day folder -> kept

        snap.enforce_retention(tmp_path, retention_days=30)

        assert sorted(p.name for p in tmp_path.iterdir()) == sorted(["2026-01-03", today, "notes"])
        assert kept.exists()
        assert (tmp_path / today / "cam-1").is_dir()

    def test_enforce_cap_no_op_when_under(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        for i in range(2):
            (tmp_path / f"{i}.jpg").write_bytes(b"x")
        snap.enforce_cap(tmp_path, cap=5)
        assert len(list(tmp_path.glob("*.jpg"))) == 2

    def test_enforce_cap_missing_root(self, tmp_path) -> None:
        from workers.ai_worker import SnapshotManager

        snap = SnapshotManager()
        snap.enforce_cap(tmp_path / "nonexistent", cap=3)  # should not raise


# ── Recognition update ─────────────────────────────────────────────────────────


def _make_strack(**kwargs):
    """Create an uninitialized STrack with all recognition fields set to defaults."""
    from pipeline.bytetrack import STrack

    t = STrack.__new__(STrack)
    t.recognized = False
    t.confidence = 0.0
    t.user_id = None
    t.sammu_user_id = None
    t.full_name = None
    t.role = None
    t.local_only = False
    t.snapshot_url = None
    t.best_sim = 0.0
    t.best_frame = None
    t.best_bbox = None
    t.recognized_frames = 0
    t.sim_sum = 0.0
    t.sim_min = None
    t.sim_max = None
    t.votes = {}
    t.first_user_id = None
    t.det_max = 0.0
    for k, v in kwargs.items():
        setattr(t, k, v)
    return t


def _fake_det():
    from pipeline.face_pipeline import BBox, FaceDetection

    return FaceDetection(
        bbox=BBox(10, 20, 90, 120),
        landmarks=None,
        detection_score=0.7,
        embedding=np.zeros(512, dtype=np.float32),
    )


class TestUpdateRecognition:
    def test_updates_confidence_when_sim_higher(self) -> None:
        from workers.ai_worker import _update_recognition

        track = _make_strack(
            recognized=True,
            confidence=0.5,
            user_id=1,
            sammu_user_id=1,
            full_name="Test",
            role="staff",
        )

        with patch(
            "workers.ai_worker.search_face",
            return_value=[
                {
                    "user_id": 1,
                    "sammu_user_id": 1,
                    "has_sammu_mapping": True,
                    "full_name": "Test",
                    "role": "staff",
                    "similarity": 0.95,
                }
            ],
        ):
            _update_recognition(track, _fake_det(), _fake_frame(), camera_id=1, threshold=0.5)
        assert track.confidence == pytest.approx(0.95)

    def test_local_only_false_when_has_sammu_mapping(self) -> None:
        from workers.ai_worker import _update_recognition

        track = _make_strack()

        with patch(
            "workers.ai_worker.search_face",
            return_value=[
                {
                    "user_id": 1,
                    "sammu_user_id": 1,
                    "has_sammu_mapping": True,
                    "full_name": "Test",
                    "role": "staff",
                    "similarity": 0.8,
                }
            ],
        ):
            _update_recognition(track, _fake_det(), _fake_frame(), camera_id=1, threshold=0.5)
        assert track.local_only is False

    def test_local_only_true_when_no_sammu_mapping(self) -> None:
        from workers.ai_worker import _update_recognition

        track = _make_strack()

        with patch(
            "workers.ai_worker.search_face",
            return_value=[
                {
                    "user_id": 5,
                    "sammu_user_id": 5,
                    "has_sammu_mapping": False,
                    "full_name": "Local User",
                    "role": "staff",
                    "similarity": 0.8,
                }
            ],
        ):
            _update_recognition(track, _fake_det(), _fake_frame(), camera_id=1, threshold=0.5)
        assert track.local_only is True

    def test_best_frame_updated_on_higher_sim(self) -> None:
        from workers.ai_worker import _update_recognition

        track = _make_strack()
        frame1 = _fake_frame()
        frame2 = _fake_frame()
        frame2[:] = 42  # distinct value

        match = {
            "user_id": 1,
            "sammu_user_id": 1,
            "has_sammu_mapping": True,
            "full_name": "T",
            "role": "staff",
            "similarity": 0.7,
        }

        with patch("workers.ai_worker.search_face", return_value=[match]):
            _update_recognition(track, _fake_det(), frame1, camera_id=1, threshold=0.5)
        assert track.best_sim == pytest.approx(0.7)
        first_best = track.best_frame.copy()

        match["similarity"] = 0.9
        with patch("workers.ai_worker.search_face", return_value=[match]):
            _update_recognition(track, _fake_det(), frame2, camera_id=1, threshold=0.5)
        assert track.best_sim == pytest.approx(0.9)
        assert not np.array_equal(track.best_frame, first_best)  # replaced with frame2

    def test_best_frame_not_updated_on_lower_sim(self) -> None:
        from workers.ai_worker import _update_recognition

        track = _make_strack()
        match = {
            "user_id": 1,
            "sammu_user_id": 1,
            "has_sammu_mapping": True,
            "full_name": "T",
            "role": "staff",
            "similarity": 0.8,
        }
        best = _fake_frame()
        best[:] = 7
        with patch("workers.ai_worker.search_face", return_value=[match]):
            _update_recognition(track, _fake_det(), best, camera_id=1, threshold=0.5)
        match["similarity"] = 0.6
        with patch("workers.ai_worker.search_face", return_value=[match]):
            _update_recognition(track, _fake_det(), _fake_frame(), camera_id=1, threshold=0.5)
        assert track.best_sim == pytest.approx(0.8)  # unchanged
        assert np.array_equal(track.best_frame, best)

    def test_no_op_when_no_matches(self) -> None:
        from workers.ai_worker import _update_recognition

        track = _make_strack()

        with patch("workers.ai_worker.search_face", return_value=[]):
            _update_recognition(track, _fake_det(), _fake_frame(), camera_id=1, threshold=0.5)
        assert not track.recognized


def _match(uid: int, sim: float, mapped: bool = True) -> dict:
    return {
        "user_id": uid,
        "sammu_user_id": uid + 1000,
        "has_sammu_mapping": mapped,
        "full_name": f"User {uid}",
        "role": "staff",
        "similarity": sim,
    }


def _feed(track, frames: list[tuple[int, float]]) -> list[np.ndarray]:
    """Run one accepted frame per (user_id, sim) through _update_recognition; return the frames."""
    from workers.ai_worker import _update_recognition

    out = []
    for n, (uid, sim) in enumerate(frames):
        frame = _fake_frame()
        frame[:] = n + 1  # every frame distinguishable
        with patch("workers.ai_worker.search_face", return_value=[_match(uid, sim, uid != 9)]):
            _update_recognition(track, _fake_det(), frame, camera_id=1, threshold=0.45)
        out.append(frame)
    return out


class TestTrackIdentityVote:
    def test_majority_overrides_first_accepted_frame(self) -> None:
        track = _make_strack()
        frames = _feed(track, [(1, 0.46), (2, 0.70), (2, 0.72), (2, 0.69)])
        assert track.user_id == 2
        assert track.sammu_user_id == 1002 and track.full_name == "User 2"
        assert track.first_user_id == 1
        # snapshot is the winner's own best frame, not a frame of the first match
        assert np.array_equal(track.best_frame, frames[2])
        assert track.confidence == pytest.approx(0.72) and track.best_sim == pytest.approx(0.72)
        assert track.best_candidates[0]["user_id"] == 2
        assert track.recognized_frames == 4

    def test_vote_tie_goes_to_higher_similarity_sum(self) -> None:
        track = _make_strack()
        _feed(track, [(1, 0.50), (2, 0.80), (1, 0.52), (2, 0.60)])
        assert track.user_id == 2  # 2 votes each; 1.40 > 1.02

    def test_identity_fields_follow_the_leader(self) -> None:
        track = _make_strack()
        _feed(track, [(9, 0.60)])
        assert track.user_id == 9 and track.local_only is True
        _feed(track, [(3, 0.70), (3, 0.70)])
        assert track.user_id == 3 and track.local_only is False

    def test_review_metrics_carry_the_vote(self) -> None:
        from workers.ai_worker import _review_metrics

        track = _make_strack(
            hits=5,
            last_update_ts=2.0,
            first_seen_ts=1.0,
            best_frontality=0.0,
            best_det_score=0.0,
            best_margin=None,
            best_candidates=[],
            best_faces_in_frame=0,
            best_frame_brightness=0.0,
        )
        _feed(track, [(1, 0.50), (2, 0.70), (2, 0.70)])
        m = _review_metrics(track, "e1")
        assert (m["votes"], m["vote_users"], m["first_user_id"]) == (2, 2, 1)

    @pytest.mark.parametrize(("min_votes", "recorded"), [(1, [1, 2]), (2, [2])])
    def test_min_vote_frames_gate(self, monkeypatch, min_votes: int, recorded: list[int]) -> None:
        from config.settings import get_settings
        from workers import ai_worker

        monkeypatch.setenv("AI_MIN_VOTE_FRAMES", str(min_votes))
        get_settings.cache_clear()
        one, two = _make_strack(hits=1), _make_strack(hits=2)
        for t in (one, two):
            t.tid, t.first_seen_ts, t.last_update_ts = 1, 0.0, 1.0
        _feed(one, [(1, 0.60)])
        _feed(two, [(2, 0.60), (2, 0.62)])
        stored = []
        with (
            patch.object(ai_worker, "_seen_recently", return_value=False),
            patch.object(ai_worker, "_mark_seen"),
            patch.object(ai_worker, "exists_recent_event", return_value=False),
            patch.object(ai_worker._snap, "save", return_value="/storage/snapshots/x.jpg"),
            patch.object(
                ai_worker,
                "insert_recognition_events_batch",
                side_effect=lambda batch, _ts: [(f"e{i}", None) for i in range(len(batch))],
            ),
            patch.object(ai_worker, "insert_event_review_data", side_effect=stored.extend),
        ):
            events = ai_worker._events_from_expired([one, two], camera_id=1)
        get_settings.cache_clear()
        assert [e["data"]["user_id"] for e in events] == recorded
        assert [r["metrics"]["votes"] for r in stored] == recorded  # user n has n votes


# ── _push_to_sammu_now ─────────────────────────────────────────────────────────


class TestPushToSammuNow:
    def test_skips_when_sync_disabled(self, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "false")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.ai_worker import _push_to_sammu_now

        # No outbox_id → return early
        event: dict = {"outbox_id": str(uuid4()), "sammu_user_id": 1, "camera_id": 1}
        asyncio.run(_push_to_sammu_now(event))
        get_settings.cache_clear()

    def test_skips_when_no_outbox_id(self, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.ai_worker import _push_to_sammu_now

        event: dict = {"sammu_user_id": 1, "camera_id": 1}
        asyncio.run(_push_to_sammu_now(event))
        get_settings.cache_clear()

    def test_marks_synced_on_success(self, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.ai_worker import _push_to_sammu_now

        event = {
            "outbox_id": str(uuid4()),
            "sammu_user_id": 42,
            "camera_id": 1,
            "seen_at": "2026-01-01T00:00:00+00:00",
            "visit_type": 1,
            "confidence": 0.9,
        }
        with (
            patch(
                "infrastructure.yii2.visit_sync.push_visit_async", return_value=(True, "", 200, 42)
            ) as mock_push,
            patch("workers.ai_worker.mark_synced") as mock_synced,
        ):
            asyncio.run(_push_to_sammu_now(event))
            mock_synced.assert_called_once()
        get_settings.cache_clear()

    def test_marks_failed_on_error(self, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("YII2_API_TOKEN", "real_token_for_test_12345678901234")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.ai_worker import _push_to_sammu_now

        event = {
            "outbox_id": str(uuid4()),
            "sammu_user_id": 42,
            "camera_id": 1,
            "seen_at": "2026-01-01T00:00:00+00:00",
            "visit_type": 1,
            "confidence": 0.9,
        }
        with (
            patch(
                "infrastructure.yii2.visit_sync.push_visit_async",
                return_value=(False, "network error", 0, None),
            ),
            patch("workers.ai_worker.mark_failed") as mock_failed,
        ):
            asyncio.run(_push_to_sammu_now(event))
            mock_failed.assert_called_once()
        get_settings.cache_clear()


# ── ai_worker_loop ─────────────────────────────────────────────────────────────


class TestAiWorkerLoop:
    def test_loop_processes_frame_and_stops(self) -> None:
        import queue
        import threading
        from workers.ai_worker import ai_worker_loop

        frame_queue: queue.Queue = queue.Queue()
        shutdown = asyncio.Event()
        mock_loop = MagicMock()
        mock_loop.is_closed.return_value = False
        frame_queue.put((1, _fake_frame()))

        with patch("workers.ai_worker._process_frame", return_value=[]):
            t = threading.Thread(
                target=ai_worker_loop, args=(frame_queue, shutdown, mock_loop), daemon=True
            )
            t.start()
            time.sleep(0.1)
            shutdown.set()
            t.join(timeout=3.0)

        assert not t.is_alive()

    def test_loop_schedules_push_for_events_with_outbox(self) -> None:
        import queue
        import threading
        from workers.ai_worker import ai_worker_loop

        outbox_id = str(uuid4())
        events = [{"outbox_id": outbox_id, "sammu_user_id": 1, "camera_id": 1}]

        frame_queue: queue.Queue = queue.Queue()
        shutdown = asyncio.Event()
        mock_loop = MagicMock()
        mock_loop.is_closed.return_value = False
        frame_queue.put((1, _fake_frame()))

        with (
            patch("workers.ai_worker._process_frame", return_value=events),
            patch("workers.ai_worker._push_to_sammu_now"),
            patch("asyncio.run_coroutine_threadsafe") as mock_rcts,
        ):
            t = threading.Thread(
                target=ai_worker_loop, args=(frame_queue, shutdown, mock_loop), daemon=True
            )
            t.start()
            time.sleep(0.1)
            shutdown.set()
            t.join(timeout=3.0)

        mock_rcts.assert_called()

    def test_loop_handles_processing_exception(self) -> None:
        import queue
        import threading
        from workers.ai_worker import ai_worker_loop

        frame_queue: queue.Queue = queue.Queue()
        shutdown = asyncio.Event()
        mock_loop = MagicMock()
        mock_loop.is_closed.return_value = False
        frame_queue.put((1, _fake_frame()))

        with patch("workers.ai_worker._process_frame", side_effect=RuntimeError("oops")):
            t = threading.Thread(
                target=ai_worker_loop, args=(frame_queue, shutdown, mock_loop), daemon=True
            )
            t.start()
            time.sleep(0.1)
            shutdown.set()
            t.join(timeout=3.0)

        assert not t.is_alive()


# ── generate_embedding_for_user ────────────────────────────────────────────────


class TestGenerateEmbedding:
    def test_returns_false_on_bad_bytes(self) -> None:
        from workers.ai_worker import generate_embedding_for_user

        # Invalid bytes that imdecode returns None for (not an empty array)
        result = asyncio.run(generate_embedding_for_user(1, b"\xff\xfe\xfd\xab\xcd" * 10))
        assert result is False

    def test_returns_false_when_no_detections(self) -> None:
        from workers.ai_worker import generate_embedding_for_user

        mock_pipe = MagicMock()
        mock_pipe.analyze.return_value = []
        with patch("workers.ai_worker._get_pipeline", return_value=mock_pipe):
            result = asyncio.run(generate_embedding_for_user(1, _fake_jpeg()))
        assert result is False

    def test_returns_false_when_embedding_is_none(self) -> None:
        from workers.ai_worker import generate_embedding_for_user

        det = MagicMock()
        det.embedding = None
        det.detection_score = 0.9
        mock_pipe = MagicMock()
        mock_pipe.analyze.return_value = [det]
        with patch("workers.ai_worker._get_pipeline", return_value=mock_pipe):
            result = asyncio.run(generate_embedding_for_user(1, _fake_jpeg()))
        assert result is False


class TestAiWorkerLoopFinally:
    def test_skips_push_when_loop_closed(self) -> None:
        """Events are not scheduled when the event loop is already closed."""
        import queue
        import threading
        from workers.ai_worker import ai_worker_loop

        events = [{"outbox_id": str(uuid4()), "sammu_user_id": 1, "camera_id": 1}]
        frame_queue: queue.Queue = queue.Queue()
        shutdown = asyncio.Event()
        mock_loop = MagicMock()
        mock_loop.is_closed.return_value = True  # loop already closed
        frame_queue.put((1, _fake_frame()))

        with (
            patch("workers.ai_worker._process_frame", return_value=(events, None)),
            patch("asyncio.run_coroutine_threadsafe") as mock_rcts,
        ):
            t = threading.Thread(
                target=ai_worker_loop, args=(frame_queue, shutdown, mock_loop), daemon=True
            )
            t.start()
            time.sleep(0.1)
            shutdown.set()
            t.join(timeout=3.0)

        mock_rcts.assert_not_called()

    def test_returns_true_on_success(self) -> None:
        from workers.ai_worker import generate_embedding_for_user

        embedding = np.zeros(512, dtype=np.float32)
        det = MagicMock()
        det.embedding = embedding
        det.detection_score = 0.95
        mock_pipe = MagicMock()
        mock_pipe.analyze.return_value = [det]
        with (
            patch("workers.ai_worker._get_pipeline", return_value=mock_pipe),
            patch("workers.ai_worker.upsert_user_embedding"),
        ):
            result = asyncio.run(generate_embedding_for_user(1, _fake_jpeg()))
        assert result is True


# ── _resolve_snapshot_path ────────────────────────────────────────────────────


class TestResolveSnapshotPath:
    def test_valid_url_returns_path(self, tmp_path: Path) -> None:
        from workers.ai_worker import _resolve_snapshot_path

        with patch("workers.ai_worker.get_settings") as mock_settings:
            mock_settings.return_value.STORAGE_LOCAL_PATH = str(tmp_path)
            result = _resolve_snapshot_path("/storage/snapshots/2026-06-11/cam-1/user-1-123.jpg")
        assert result == (tmp_path / "2026-06-11/cam-1/user-1-123.jpg").resolve()

    def test_none_returns_none(self) -> None:
        from workers.ai_worker import _resolve_snapshot_path

        assert _resolve_snapshot_path(None) is None

    def test_wrong_prefix_returns_none(self) -> None:
        from workers.ai_worker import _resolve_snapshot_path

        assert _resolve_snapshot_path("/other/path/file.jpg") is None


# ── push_photo_async ──────────────────────────────────────────────────────────


class TestPushPhotoAsync:
    def test_success_returns_photo_url(self, tmp_path: Path) -> None:
        from infrastructure.yii2.visit_sync import push_photo_async
        import httpx

        photo = tmp_path / "test.jpg"
        photo.write_bytes(b"FAKEJPEG")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"ok": True, "photo_url": "/cam-1/2026-06-11/42.jpg"}

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(return_value=mock_resp)
            mock_client_cls.return_value = mock_client

            ok, result = asyncio.run(
                push_photo_async(
                    url="https://example.com/api",
                    token="tok",
                    visit_id=42,
                    camera_id=1,
                    photo_path=photo,
                )
            )
        assert ok is True
        assert result == "/cam-1/2026-06-11/42.jpg"

    def test_network_error_returns_false(self, tmp_path: Path) -> None:
        from infrastructure.yii2.visit_sync import push_photo_async
        import httpx

        photo = tmp_path / "test.jpg"
        photo.write_bytes(b"FAKEJPEG")

        with patch("httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.post = AsyncMock(side_effect=httpx.RequestError("timeout"))
            mock_client_cls.return_value = mock_client

            ok, result = asyncio.run(
                push_photo_async(
                    url="https://example.com/api",
                    token="tok",
                    visit_id=42,
                    camera_id=1,
                    photo_path=photo,
                )
            )
        assert ok is False
        assert "network" in result
