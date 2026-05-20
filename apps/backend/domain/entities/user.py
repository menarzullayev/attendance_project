"""User entity — talaba, o'qituvchi, admin (Yii2'dan sync)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from ..value_objects import Embedding


class Role(StrEnum):
    """User role hierarchy."""

    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    DEAN = "dean"
    DEPT_HEAD = "dept_head"
    TEACHER = "teacher"
    STUDENT = "student"
    VIEWER = "viewer"


@dataclass(slots=True)
class User:
    """User aggregate root (mirrored from sammu.uz Yii2)."""

    id: int
    full_name: str
    role: Role
    group_id: int | None = None  # students only
    department_id: int | None = None  # teachers/admins
    faculty_id: int | None = None
    photo_url: str | None = None
    embedding: Embedding | None = None
    email: str | None = None
    phone: str | None = None
    is_active: bool = True
    synced_at: datetime = field(default_factory=datetime.utcnow)

    def has_embedding(self) -> bool:
        return self.embedding is not None

    def is_student(self) -> bool:
        return self.role == Role.STUDENT

    def is_teacher(self) -> bool:
        return self.role == Role.TEACHER

    def is_admin(self) -> bool:
        return self.role in (Role.ADMIN, Role.SUPER_ADMIN)
