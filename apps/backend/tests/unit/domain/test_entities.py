"""Tests for domain entities."""

from __future__ import annotations

from datetime import datetime, timedelta

from domain.entities import (
    Camera,
    CameraStatus,
    RecognitionEvent,
    Role,
    SyncStatus,
    User,
)
from domain.value_objects import Confidence


class TestUser:
    def test_student_role(self) -> None:
        u = User(id=1, full_name="A B C", role=Role.STUDENT)
        assert u.is_student()
        assert not u.is_teacher()
        assert not u.is_admin()

    def test_admin_includes_super_admin(self) -> None:
        for r in (Role.ADMIN, Role.SUPER_ADMIN):
            u = User(id=1, full_name="X", role=r)
            assert u.is_admin()

    def test_no_embedding_by_default(self) -> None:
        u = User(id=1, full_name="X", role=Role.STUDENT)
        assert not u.has_embedding()


class TestRecognitionEvent:
    def test_high_confidence_event(self) -> None:
        ev = RecognitionEvent(
            user_id=1,
            full_name="X Y",
            role=Role.STUDENT,
            confidence=Confidence(0.95),
            camera_id=1,
        )
        assert ev.is_high_confidence()
        assert not ev.is_low_confidence()

    def test_low_confidence_event(self) -> None:
        ev = RecognitionEvent(
            user_id=1,
            full_name="X Y",
            role=Role.STUDENT,
            confidence=Confidence(0.40),
            camera_id=1,
        )
        assert ev.is_low_confidence()

    def test_with_status_returns_new_instance(self) -> None:
        ev = RecognitionEvent(
            user_id=1,
            full_name="X",
            role=Role.STUDENT,
            confidence=Confidence(0.8),
            camera_id=1,
        )
        updated = ev.with_status(SyncStatus.SYNCED)
        assert ev.status == SyncStatus.PENDING
        assert updated.status == SyncStatus.SYNCED
        assert ev is not updated


class TestCamera:
    def test_healthy_when_recently_seen(self) -> None:
        cam = Camera(
            id=1,
            name="Main",
            location="Gate",
            rtsp_url="rtsp://x",
            last_seen=datetime.utcnow(),
        )
        assert cam.is_healthy()

    def test_unhealthy_when_old_last_seen(self) -> None:
        cam = Camera(
            id=1,
            name="Main",
            location="Gate",
            rtsp_url="rtsp://x",
            last_seen=datetime.utcnow() - timedelta(hours=1),
        )
        assert not cam.is_healthy()

    def test_unhealthy_when_status_not_active(self) -> None:
        cam = Camera(
            id=1,
            name="Main",
            location="Gate",
            rtsp_url="rtsp://x",
            status=CameraStatus.OFFLINE,
            last_seen=datetime.utcnow(),
        )
        assert not cam.is_healthy()
