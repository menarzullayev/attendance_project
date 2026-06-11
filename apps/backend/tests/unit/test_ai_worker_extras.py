"""Unit tests — ai_worker gates, SnapshotManager, _push_to_sammu_now, loop."""

from __future__ import annotations

import asyncio
import os
import time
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
        snap.enforce_cap(tmp_path, cap=3)
        assert len(list(tmp_path.glob("*.jpg"))) == 3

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


class TestUpdateRecognition:
    def test_updates_confidence_when_sim_higher(self) -> None:
        from workers.ai_worker import _update_recognition
        from pipeline.bytetrack import STrack

        track = STrack.__new__(STrack)
        track.recognized = True
        track.confidence = 0.5
        track.user_id = 1
        track.sammu_user_id = 1
        track.full_name = "Test"
        track.role = "staff"
        track.local_only = False
        track.snapshot_url = None

        fake_embed = np.zeros(512, dtype=np.float32).tobytes()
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
            _update_recognition(track, fake_embed, _fake_frame(), camera_id=1, threshold=0.5)
        assert track.confidence == pytest.approx(0.95)

    def test_local_only_false_when_has_sammu_mapping(self) -> None:
        from workers.ai_worker import _update_recognition
        from pipeline.bytetrack import STrack

        track = STrack.__new__(STrack)
        track.recognized = False
        track.confidence = 0.0

        fake_embed = np.zeros(512, dtype=np.float32).tobytes()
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
            _update_recognition(track, fake_embed, _fake_frame(), camera_id=1, threshold=0.5)
        assert track.local_only is False

    def test_local_only_true_when_no_sammu_mapping(self) -> None:
        from workers.ai_worker import _update_recognition
        from pipeline.bytetrack import STrack

        track = STrack.__new__(STrack)
        track.recognized = False
        track.confidence = 0.0

        fake_embed = np.zeros(512, dtype=np.float32).tobytes()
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
            _update_recognition(track, fake_embed, _fake_frame(), camera_id=1, threshold=0.5)
        assert track.local_only is True

    def test_no_op_when_no_matches(self) -> None:
        from workers.ai_worker import _update_recognition
        from pipeline.bytetrack import STrack

        track = STrack.__new__(STrack)
        track.recognized = False
        track.confidence = 0.0

        fake_embed = np.zeros(512, dtype=np.float32).tobytes()
        with patch("workers.ai_worker.search_face", return_value=[]):
            _update_recognition(track, fake_embed, _fake_frame(), camera_id=1, threshold=0.5)
        assert not track.recognized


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
                "infrastructure.yii2.visit_sync.push_visit_async", return_value=(True, "", 200)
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
                return_value=(False, "network error", 0),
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

        with patch("workers.ai_worker._process_frame", return_value=([], None)):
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
            patch("workers.ai_worker._process_frame", return_value=(events, None)),
            patch("workers.ai_worker._push_to_sammu_now"),
            patch("workers.ai_worker.publish"),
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
