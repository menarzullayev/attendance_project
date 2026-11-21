"""Yii2 API client interfaces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

from domain.entities import User


@dataclass(frozen=True)
class Yii2Faculty:
    """Yii2 faculty record (raw)."""

    id: int
    name_uz: str
    name_ru: str | None = None
    name_en: str | None = None
    code: str | None = None


@dataclass(frozen=True)
class Yii2Department:
    """Yii2 department record."""

    id: int
    faculty_id: int
    name_uz: str
    name_ru: str | None = None
    code: str | None = None


@dataclass(frozen=True)
class Yii2Group:
    """Yii2 group record."""

    id: int
    department_id: int
    name: str
    year: int | None = None
    academic_year: str | None = None


class IYii2Client(ABC):
    """sammu.uz Yii2 API client interface."""

    @abstractmethod
    async def list_users(
        self,
        *,
        role: str | None = None,
        updated_after: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[User]: ...

    @abstractmethod
    async def get_user(self, user_id: int) -> User | None: ...

    @abstractmethod
    async def list_faculties(self) -> Sequence[Yii2Faculty]: ...

    @abstractmethod
    async def list_departments(self) -> Sequence[Yii2Department]: ...

    @abstractmethod
    async def list_groups(self) -> Sequence[Yii2Group]: ...

    @abstractmethod
    async def download_photo(self, photo_url: str) -> bytes: ...


class IMasterSyncClient(ABC):
    """Outbound sync to sammu.uz Yii2 (Edge → Master)."""

    @abstractmethod
    async def push_events(
        self,
        events: Sequence[dict[str, object]],
        *,
        idempotency_key: str,
        edge_node_id: str,
    ) -> dict[str, int]:
        """Returns {accepted, duplicate, rejected}."""
