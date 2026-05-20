"""Repository interfaces (ABCs) — implemented in infrastructure layer."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Sequence
from uuid import UUID

from domain.entities import Camera, RecognitionEvent, SyncStatus, User


class IUserRepository(ABC):
    """User persistence interface."""

    @abstractmethod
    async def get_by_id(self, user_id: int) -> User | None: ...

    @abstractmethod
    async def list(
        self,
        *,
        role: str | None = None,
        faculty_id: int | None = None,
        department_id: int | None = None,
        group_id: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[User]: ...

    @abstractmethod
    async def upsert(self, user: User) -> User: ...

    @abstractmethod
    async def delete(self, user_id: int) -> None: ...

    @abstractmethod
    async def count(self) -> int: ...


class IRecognitionEventRepository(ABC):
    """Recognition event persistence interface."""

    @abstractmethod
    async def append(self, event: RecognitionEvent) -> RecognitionEvent: ...

    @abstractmethod
    async def get_by_id(self, event_id: UUID) -> RecognitionEvent | None: ...

    @abstractmethod
    async def exists_recent(
        self, user_id: int, camera_id: int, within_seconds: int
    ) -> bool: ...

    @abstractmethod
    async def list_today(
        self, *, limit: int = 100, offset: int = 0
    ) -> Sequence[RecognitionEvent]: ...

    @abstractmethod
    async def list_pending_sync(self, limit: int = 100) -> Sequence[RecognitionEvent]: ...

    @abstractmethod
    async def mark_synced(self, event_ids: Sequence[UUID]) -> int: ...

    @abstractmethod
    async def mark_failed(self, event_ids: Sequence[UUID], error: str) -> int: ...

    @abstractmethod
    async def first_seen_today(self, user_id: int) -> datetime | None: ...


class ICameraRepository(ABC):
    """Camera persistence interface."""

    @abstractmethod
    async def get_by_id(self, camera_id: int) -> Camera | None: ...

    @abstractmethod
    async def list_active(self) -> Sequence[Camera]: ...

    @abstractmethod
    async def update_status(self, camera_id: int, status: str) -> None: ...

    @abstractmethod
    async def heartbeat(self, camera_id: int) -> None: ...
