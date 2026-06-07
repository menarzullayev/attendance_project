"""Tests for domain entities."""

from __future__ import annotations

from domain.entities import Role, User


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
