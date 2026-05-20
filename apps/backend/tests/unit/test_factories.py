"""Test that factories produce valid model instances."""

from __future__ import annotations

from tests.factories import (
    AuthUserFactory,
    CameraFactory,
    DepartmentFactory,
    FacultyFactory,
    GroupFactory,
    RecognitionEventFactory,
    UserFactory,
)


def test_user_factory_produces_valid_user() -> None:
    user = UserFactory.build()
    assert user.id >= 10000
    assert user.full_name
    assert user.role in ("student", "teacher")
    assert user.email.endswith("@test.sammu.uz")
    assert user.phone.startswith("+998")


def test_faculty_factory() -> None:
    fac = FacultyFactory.build()
    assert fac.id >= 1000
    assert fac.name_uz


def test_department_factory() -> None:
    dept = DepartmentFactory.build()
    assert dept.id >= 2000
    assert dept.faculty_id == 1000


def test_group_factory() -> None:
    grp = GroupFactory.build()
    assert grp.id >= 3000
    assert grp.year in range(1, 5)
    assert grp.academic_year == "2024-2025"


def test_camera_factory() -> None:
    cam = CameraFactory.build()
    assert cam.status == "active"
    assert cam.rtsp_url.startswith("rtsp://")


def test_recognition_event_factory() -> None:
    ev = RecognitionEventFactory.build()
    assert 0.5 <= ev.confidence <= 0.99
    assert ev.status == "pending"
    assert ev.id is not None


def test_auth_user_factory() -> None:
    u = AuthUserFactory.build()
    assert u.role == "admin"
    assert u.is_active
    assert u.password_hash.startswith("$2b$")
