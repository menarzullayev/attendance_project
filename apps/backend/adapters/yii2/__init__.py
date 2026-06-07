"""Yii2 API client interfaces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Sequence

from domain.entities import User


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
    async def download_photo(self, photo_url: str) -> bytes: ...
