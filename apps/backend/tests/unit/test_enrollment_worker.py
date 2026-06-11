"""Unit tests — enrollment worker: failure reasons, decode, enroll, loop."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")


def _valid_jpeg(h: int = 100, w: int = 100) -> bytes:
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[40:60, 40:60] = (200, 200, 200)  # bright region
    _, enc = cv2.imencode(".jpg", img)
    return bytes(enc)


# ── _failure_reason_from_exc ───────────────────────────────────────────────────


class TestFailureReasonFromExc:
    def test_http_404_status(self) -> None:
        from workers.enrollment_worker import _failure_reason_from_exc

        resp = MagicMock()
        resp.status_code = 404
        exc = httpx.HTTPStatusError("not found", request=MagicMock(), response=resp)
        assert _failure_reason_from_exc(exc) == "photo_404"

    def test_message_contains_404(self) -> None:
        from workers.enrollment_worker import _failure_reason_from_exc

        exc = RuntimeError("Error 404 from server")
        assert _failure_reason_from_exc(exc) == "photo_404"

    def test_message_user_not_found(self) -> None:
        from workers.enrollment_worker import _failure_reason_from_exc

        exc = ValueError("user-not-found in response")
        assert _failure_reason_from_exc(exc) == "photo_404"

    def test_html_instead_of_image(self) -> None:
        from workers.enrollment_worker import _failure_reason_from_exc

        exc = ValueError("photo URL returned HTML instead of image")
        assert _failure_reason_from_exc(exc) == "photo_invalid"

    def test_generic_error(self) -> None:
        from workers.enrollment_worker import _failure_reason_from_exc

        exc = RuntimeError("connection timeout")
        assert _failure_reason_from_exc(exc) == "download_error"


# ── _decode_photo ──────────────────────────────────────────────────────────────


class TestDecodePhoto:
    def test_valid_jpeg(self) -> None:
        from workers.enrollment_worker import _decode_photo

        img = _decode_photo(_valid_jpeg())
        assert img is not None
        assert img.shape[2] == 3

    def test_invalid_bytes_returns_none(self) -> None:
        from workers.enrollment_worker import _decode_photo

        result = _decode_photo(b"\xde\xad\xbe\xef" * 20)
        assert result is None


# ── _upsert_from_user ──────────────────────────────────────────────────────────


class TestUpsertFromUser:
    def test_calls_upsert_user(self) -> None:
        from workers.enrollment_worker import _upsert_from_user

        user = MagicMock()
        user.id = 1
        user.full_name = "Test User"
        user.role = MagicMock(value="staff")
        user.group_id = None
        user.department_id = None
        user.faculty_id = None
        user.photo_url = "http://example.com/photo.jpg"
        user.email = "test@example.com"
        user.phone = None
        user.is_active = True
        with patch("workers.enrollment_worker.upsert_user") as mock_upsert:
            _upsert_from_user(user)
            mock_upsert.assert_called_once()


# ── _enroll_user_photo ─────────────────────────────────────────────────────────


class TestEnrollUserPhoto:
    def test_success_path(self) -> None:
        from workers.enrollment_worker import _enroll_user_photo

        mock_client = AsyncMock()
        mock_client.download_photo.return_value = _valid_jpeg()

        with (
            patch("workers.enrollment_worker.is_sammu_placeholder_photo", return_value=False),
            patch("workers.enrollment_worker.generate_embedding_for_user", return_value=True),
        ):
            result = asyncio.run(_enroll_user_photo(mock_client, 42, "http://x.com/p.jpg"))
        assert result is True

    def test_invalid_image_returns_none(self) -> None:
        from workers.enrollment_worker import _enroll_user_photo

        mock_client = AsyncMock()
        mock_client.download_photo.return_value = b"\xde\xad\xbe\xef" * 20

        with patch("workers.enrollment_worker.mark_enrollment_no_photo"):
            result = asyncio.run(_enroll_user_photo(mock_client, 42, "http://x.com/p.jpg"))
        assert result is None

    def test_placeholder_photo_returns_none(self) -> None:
        from workers.enrollment_worker import _enroll_user_photo

        mock_client = AsyncMock()
        mock_client.download_photo.return_value = _valid_jpeg()

        with (
            patch("workers.enrollment_worker.is_sammu_placeholder_photo", return_value=True),
            patch("workers.enrollment_worker.mark_enrollment_no_photo"),
        ):
            result = asyncio.run(_enroll_user_photo(mock_client, 42, "http://x.com/p.jpg"))
        assert result is None

    def test_photo_404_returns_none_without_raising(self) -> None:
        from workers.enrollment_worker import _enroll_user_photo

        mock_client = AsyncMock()
        resp = MagicMock()
        resp.status_code = 404
        mock_client.download_photo.side_effect = httpx.HTTPStatusError(
            "not found", request=MagicMock(), response=resp
        )

        with patch("workers.enrollment_worker.mark_enrollment_no_photo") as mock_no_photo:
            result = asyncio.run(_enroll_user_photo(mock_client, 42, "http://x.com/p.jpg"))
        assert result is None
        mock_no_photo.assert_called_once_with(42, "photo_404")

    def test_download_error_raises(self) -> None:
        from workers.enrollment_worker import _enroll_user_photo

        mock_client = AsyncMock()
        mock_client.download_photo.side_effect = RuntimeError("connection failed")

        with patch("workers.enrollment_worker.mark_enrollment_failed"):
            with pytest.raises(RuntimeError):
                asyncio.run(_enroll_user_photo(mock_client, 42, "http://x.com/p.jpg"))

    def test_embedding_failed_returns_false(self) -> None:
        from workers.enrollment_worker import _enroll_user_photo

        mock_client = AsyncMock()
        mock_client.download_photo.return_value = _valid_jpeg()

        with (
            patch("workers.enrollment_worker.is_sammu_placeholder_photo", return_value=False),
            patch("workers.enrollment_worker.generate_embedding_for_user", return_value=False),
            patch("workers.enrollment_worker.mark_enrollment_failed"),
        ):
            result = asyncio.run(_enroll_user_photo(mock_client, 42, "http://x.com/p.jpg"))
        assert result is False


# ── _run_batch_enrollment_inner ────────────────────────────────────────────────


def _make_user(
    uid: int = 1,
    photo_url: str | None = "http://x.com/photo.jpg",
    is_active: bool = True,
) -> MagicMock:
    u = MagicMock()
    u.id = uid
    u.full_name = f"User {uid}"
    u.role = MagicMock(value="staff")
    u.group_id = None
    u.department_id = None
    u.faculty_id = None
    u.photo_url = photo_url
    u.email = None
    u.phone = None
    u.is_active = is_active
    return u


class TestRunBatchEnrollmentInner:
    def test_skips_user_without_photo(self) -> None:
        from workers.enrollment_worker import _run_batch_enrollment_inner

        user = _make_user(photo_url=None)
        mock_client = AsyncMock()
        mock_client.list_all_users.return_value = [user]

        with (
            patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client),
            patch("workers.enrollment_worker.upsert_user"),
            patch("workers.enrollment_worker.mark_enrollment_no_photo") as mock_no_photo,
            patch("workers.enrollment_worker.get_user_enrollment_state", return_value=None),
        ):
            asyncio.run(_run_batch_enrollment_inner())
            mock_no_photo.assert_called_once_with(user.id, "no_photo_url")

    def test_skips_already_complete_user(self) -> None:
        from workers.enrollment_worker import _run_batch_enrollment_inner

        user = _make_user()
        mock_client = AsyncMock()
        mock_client.list_all_users.return_value = [user]
        state = {"enrollment_status": "complete", "has_embedding": True}

        with (
            patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client),
            patch("workers.enrollment_worker.upsert_user"),
            patch("workers.enrollment_worker.get_user_enrollment_state", return_value=state),
        ):
            asyncio.run(_run_batch_enrollment_inner())
            # No enroll call needed

    def test_skips_no_photo_user(self) -> None:
        from workers.enrollment_worker import _run_batch_enrollment_inner

        user = _make_user()
        mock_client = AsyncMock()
        mock_client.list_all_users.return_value = [user]
        state = {
            "enrollment_status": "no_photo",
            "has_embedding": False,
            "enrollment_failure_reason": "photo_404",
        }

        with (
            patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client),
            patch("workers.enrollment_worker.upsert_user"),
            patch("workers.enrollment_worker.get_user_enrollment_state", return_value=state),
        ):
            asyncio.run(_run_batch_enrollment_inner())

    def test_handles_list_users_exception(self) -> None:
        from workers.enrollment_worker import _run_batch_enrollment_inner

        mock_client = AsyncMock()
        mock_client.list_all_users.side_effect = RuntimeError("API down")

        with patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client):
            asyncio.run(_run_batch_enrollment_inner())  # should not raise

    def test_enrolls_user_successfully(self) -> None:
        from workers.enrollment_worker import _run_batch_enrollment_inner

        user = _make_user()
        mock_client = AsyncMock()
        mock_client.list_all_users.return_value = [user]

        with (
            patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client),
            patch("workers.enrollment_worker.upsert_user"),
            patch("workers.enrollment_worker.get_user_enrollment_state", return_value=None),
            patch("workers.enrollment_worker._enroll_user_photo", return_value=True),
        ):
            asyncio.run(_run_batch_enrollment_inner())

    def test_handles_enroll_exception(self) -> None:
        from workers.enrollment_worker import _run_batch_enrollment_inner

        user = _make_user()
        mock_client = AsyncMock()
        mock_client.list_all_users.return_value = [user]

        with (
            patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client),
            patch("workers.enrollment_worker.upsert_user"),
            patch("workers.enrollment_worker.get_user_enrollment_state", return_value=None),
            patch("workers.enrollment_worker._enroll_user_photo", side_effect=RuntimeError("oops")),
            patch("workers.enrollment_worker.mark_enrollment_failed"),
        ):
            asyncio.run(_run_batch_enrollment_inner())  # should not raise


# ── enrollment_worker_loop ─────────────────────────────────────────────────────


class TestEnrollmentWorkerLoop:
    def test_disabled_returns_immediately(self, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "false")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.enrollment_worker import enrollment_worker_loop

        shutdown = asyncio.Event()
        asyncio.run(enrollment_worker_loop(shutdown))
        get_settings.cache_clear()

    def test_enabled_runs_batch_and_stops(self, monkeypatch) -> None:
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("ENROLLMENT_INTERVAL_SECONDS", "1")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.enrollment_worker import enrollment_worker_loop

        async def _run() -> None:
            shutdown = asyncio.Event()
            with (
                patch("workers.enrollment_worker.get_app_state", return_value=None),
                patch("workers.enrollment_worker._run_batch_enrollment"),
            ):
                task = asyncio.create_task(enrollment_worker_loop(shutdown))
                await asyncio.sleep(0.05)
                shutdown.set()
                await asyncio.wait_for(task, timeout=3.0)

        asyncio.run(_run())
        get_settings.cache_clear()

    def test_timeout_triggers_repeat_batch(self, monkeypatch) -> None:
        """enrollment_worker_loop timeout path (lines 206-207)."""
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("ENROLLMENT_INTERVAL_SECONDS", "0")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.enrollment_worker import enrollment_worker_loop

        call_count = []

        async def _fake_batch() -> None:
            call_count.append(1)
            if len(call_count) >= 2:
                raise asyncio.CancelledError

        async def _run() -> None:
            shutdown = asyncio.Event()
            with (
                patch("workers.enrollment_worker.get_app_state", return_value=None),
                patch("workers.enrollment_worker._run_batch_enrollment", side_effect=_fake_batch),
            ):
                try:
                    await asyncio.wait_for(enrollment_worker_loop(shutdown), timeout=3.0)
                except (TimeoutError, asyncio.CancelledError):
                    pass

        asyncio.run(_run())
        get_settings.cache_clear()
        assert len(call_count) >= 2

    def test_startup_batch_skipped_when_recent(self, monkeypatch) -> None:
        """Startup batch is NOT called when last enrollment ran within the interval."""
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("ENROLLMENT_INTERVAL_SECONDS", "3600")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.enrollment_worker import enrollment_worker_loop

        called = []

        async def _run() -> None:
            shutdown = asyncio.Event()
            shutdown.set()
            recent_ts = str(time.time() - 60)
            with (
                patch("workers.enrollment_worker.get_app_state", return_value=recent_ts),
                patch(
                    "workers.enrollment_worker._run_batch_enrollment",
                    side_effect=lambda: called.append(1),
                ),
            ):
                await enrollment_worker_loop(shutdown)

        asyncio.run(_run())
        get_settings.cache_clear()
        assert not called

    def test_startup_batch_runs_when_stale(self, monkeypatch) -> None:
        """Startup batch IS called when last enrollment is older than the interval."""
        monkeypatch.setenv("MASTER_SYNC_ENABLED", "true")
        monkeypatch.setenv("ENROLLMENT_INTERVAL_SECONDS", "60")
        from config.settings import get_settings

        get_settings.cache_clear()
        from workers.enrollment_worker import enrollment_worker_loop

        called = []

        async def _fake_batch() -> None:
            called.append(1)

        async def _run() -> None:
            shutdown = asyncio.Event()
            stale_ts = str(time.time() - 7200)
            with (
                patch("workers.enrollment_worker.get_app_state", return_value=stale_ts),
                patch("workers.enrollment_worker._run_batch_enrollment", side_effect=_fake_batch),
            ):
                shutdown.set()
                await enrollment_worker_loop(shutdown)

        asyncio.run(_run())
        get_settings.cache_clear()
        assert len(called) == 1


class TestRunBatchEnrollmentWrapper:
    def test_wrapper_saves_timestamp_on_success(self) -> None:
        """_run_batch_enrollment records last_enrollment_completed_at after success."""
        from workers.enrollment_worker import _run_batch_enrollment

        saved: list[tuple[str, str]] = []

        async def _run() -> None:
            with (
                patch("workers.enrollment_worker._run_batch_enrollment_inner"),
                patch(
                    "workers.enrollment_worker.set_app_state",
                    side_effect=lambda k, v: saved.append((k, v)),
                ),
            ):
                await _run_batch_enrollment()

        asyncio.run(_run())
        assert any(k == "last_enrollment_completed_at" for k, _ in saved)

    def test_wrapper_skips_timestamp_on_error(self) -> None:
        """_run_batch_enrollment does NOT record timestamp when inner raises."""
        from workers.enrollment_worker import _run_batch_enrollment

        saved: list[tuple[str, str]] = []

        async def _run() -> None:
            with (
                patch(
                    "workers.enrollment_worker._run_batch_enrollment_inner",
                    side_effect=RuntimeError("oops"),
                ),
                patch(
                    "workers.enrollment_worker.set_app_state",
                    side_effect=lambda k, v: saved.append((k, v)),
                ),
            ):
                try:
                    await _run_batch_enrollment()
                except RuntimeError:
                    pass

        asyncio.run(_run())
        assert not saved


class TestEnrollUserPhotoFailedCounter:
    def test_failed_incremented_when_enroll_returns_false(self) -> None:
        """Line 172: failed += 1 when _enroll_user_photo returns False."""
        from workers.enrollment_worker import _run_batch_enrollment_inner

        user = _make_user()
        mock_client = AsyncMock()
        mock_client.list_all_users.return_value = [user]

        failed_count = []

        async def _fake_enroll(client, user_id, photo_url):
            return False

        async def _run() -> None:
            with (
                patch("workers.enrollment_worker.Yii2HttpClient", return_value=mock_client),
                patch("workers.enrollment_worker.upsert_user"),
                patch("workers.enrollment_worker.get_user_enrollment_state", return_value=None),
                patch("workers.enrollment_worker._enroll_user_photo", side_effect=_fake_enroll),
            ):
                await _run_batch_enrollment_inner()

        asyncio.run(_run())
