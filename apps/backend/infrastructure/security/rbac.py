"""RBAC permissions (lightweight — no Casbin dependency for Phase 2).

Role hierarchy:
  super_admin > admin > dean > dept_head > teacher > student > viewer
"""

from __future__ import annotations

from domain.entities import Role


# Role rank — higher = more privileges
RANK: dict[Role, int] = {
    Role.SUPER_ADMIN: 100,
    Role.ADMIN: 80,
    Role.DEAN: 60,
    Role.DEPT_HEAD: 50,
    Role.TEACHER: 30,
    Role.STUDENT: 10,
    Role.VIEWER: 5,
}


# Permissions (action: minimum role required)
PERMISSIONS: dict[str, Role] = {
    # User management
    "users:read": Role.TEACHER,           # teachers can see their groups
    "users:list_all": Role.DEPT_HEAD,     # full list requires dept_head+
    "users:write": Role.ADMIN,
    "users:delete": Role.SUPER_ADMIN,
    # Attendance
    "attendance:read_own": Role.STUDENT,
    "attendance:read_all": Role.DEAN,
    "attendance:read_department": Role.DEPT_HEAD,
    "attendance:export": Role.DEPT_HEAD,
    # Cameras
    "cameras:read": Role.DEPT_HEAD,
    "cameras:write": Role.ADMIN,
    # Audit
    "audit:read": Role.ADMIN,
    # Settings
    "settings:read": Role.ADMIN,
    "settings:write": Role.SUPER_ADMIN,
    # Reports
    "reports:generate": Role.DEPT_HEAD,
    "reports:download_all": Role.DEAN,
}


def has_permission(user_role: Role | str, action: str) -> bool:
    """Check if a role can perform an action."""
    required = PERMISSIONS.get(action)
    if required is None:
        return False
    role = Role(user_role) if isinstance(user_role, str) else user_role
    return RANK.get(role, 0) >= RANK.get(required, 999)


def require_role(user_role: Role | str, min_role: Role) -> bool:
    """Check if user role is at least min_role."""
    role = Role(user_role) if isinstance(user_role, str) else user_role
    return RANK.get(role, 0) >= RANK.get(min_role, 999)
