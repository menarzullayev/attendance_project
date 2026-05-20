"""Yii2 HTTP client implementation."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

import httpx
from loguru import logger

from adapters.yii2 import (
    IYii2Client,
    Yii2Department,
    Yii2Faculty,
    Yii2Group,
)
from config.settings import get_settings
from domain.entities import Role, User


class Yii2HttpClient(IYii2Client):
    """Async HTTP client for sammu.uz Yii2 API."""

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings.YII2_API_BASE_URL
        self.token = settings.YII2_API_TOKEN.get_secret_value()
        self.timeout = 30.0

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=self.timeout,
            http2=True,
        )

    def _user_from_dict(self, data: dict[str, Any]) -> User:
        """Map Yii2 user dict → domain User."""
        return User(
            id=int(data["id"]),
            full_name=data.get("full_name", ""),
            role=Role(data.get("role", "student")),
            group_id=data.get("group_id"),
            department_id=data.get("department_id"),
            faculty_id=data.get("faculty_id"),
            photo_url=data.get("photo_url"),
            email=data.get("email"),
            phone=data.get("phone"),
            is_active=data.get("is_active", True),
        )

    async def list_users(
        self,
        *,
        role: str | None = None,
        updated_after: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[User]:
        async with self._client() as client:
            params: dict[str, Any] = {"limit": limit, "offset": offset}
            if role:
                params["role"] = role
            if updated_after:
                params["updated_after"] = updated_after.isoformat()
            response = await client.get("/users", params=params)
            response.raise_for_status()
            data = response.json()
        return [self._user_from_dict(item) for item in data.get("items", [])]

    async def get_user(self, user_id: int) -> User | None:
        async with self._client() as client:
            response = await client.get(f"/users/{user_id}")
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return self._user_from_dict(response.json())

    async def list_faculties(self) -> Sequence[Yii2Faculty]:
        async with self._client() as client:
            response = await client.get("/faculties")
            response.raise_for_status()
            items = response.json().get("items", [])
        return [
            Yii2Faculty(
                id=item["id"],
                name_uz=item["name_uz"],
                name_ru=item.get("name_ru"),
                name_en=item.get("name_en"),
                code=item.get("code"),
            )
            for item in items
        ]

    async def list_departments(self) -> Sequence[Yii2Department]:
        async with self._client() as client:
            response = await client.get("/departments")
            response.raise_for_status()
            items = response.json().get("items", [])
        return [
            Yii2Department(
                id=item["id"],
                faculty_id=item["faculty_id"],
                name_uz=item["name_uz"],
                name_ru=item.get("name_ru"),
                code=item.get("code"),
            )
            for item in items
        ]

    async def list_groups(self) -> Sequence[Yii2Group]:
        async with self._client() as client:
            response = await client.get("/groups")
            response.raise_for_status()
            items = response.json().get("items", [])
        return [
            Yii2Group(
                id=item["id"],
                department_id=item["department_id"],
                name=item["name"],
                year=item.get("year"),
                academic_year=item.get("academic_year"),
            )
            for item in items
        ]

    async def download_photo(self, photo_url: str) -> bytes:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(photo_url)
            response.raise_for_status()
            return response.content


__all__ = ["Yii2HttpClient"]
