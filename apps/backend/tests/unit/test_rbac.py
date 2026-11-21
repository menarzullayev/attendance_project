"""RBAC unit tests."""

from __future__ import annotations

import pytest

from domain.entities import Role
from infrastructure.security import has_permission, require_role


class TestRBACHierarchy:
    @pytest.mark.parametrize(
        ("user_role", "required", "expected"),
        [
            (Role.SUPER_ADMIN, Role.STUDENT, True),
            (Role.ADMIN, Role.DEAN, True),
            (Role.DEAN, Role.ADMIN, False),
            (Role.STUDENT, Role.STUDENT, True),
            (Role.VIEWER, Role.STUDENT, False),
        ],
    )
    def test_require_role(
        self, user_role: Role, required: Role, expected: bool
    ) -> None:
        assert require_role(user_role, required) is expected

    def test_require_role_accepts_string(self) -> None:
        assert require_role("admin", Role.DEAN) is True

    def test_super_admin_has_all_permissions(self) -> None:
        for action in [
            "users:read",
            "users:write",
            "users:delete",
            "attendance:read_all",
            "audit:read",
            "settings:write",
        ]:
            assert has_permission(Role.SUPER_ADMIN, action), f"failed for {action}"

    def test_student_cannot_write_users(self) -> None:
        assert not has_permission(Role.STUDENT, "users:write")
        assert not has_permission(Role.STUDENT, "users:delete")

    def test_student_can_read_own_attendance(self) -> None:
        assert has_permission(Role.STUDENT, "attendance:read_own")

    def test_unknown_action_denied(self) -> None:
        assert not has_permission(Role.SUPER_ADMIN, "does:not_exist")

    def test_dean_can_export(self) -> None:
        assert has_permission(Role.DEAN, "attendance:export")
        assert has_permission(Role.DEAN, "reports:generate")
