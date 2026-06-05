"""Yii2 HTTP client implementation — real sammu.uz API.

Auth: token query param (not Bearer header).
Base URL: https://www.sammu.uz/uz/api
Endpoints:
  GET  ?type=batch-profile-photos  → all staff with photo URLs
  POST ?type=visit-api             → record attendance visit
"""

from __future__ import annotations

import asyncio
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
    """Async HTTP client for sammu.uz Yii2 API.

    Auth is passed as ?token= query param per sammu.uz API design.
    All requests must use /uz/ language prefix to avoid redirects that lose POST body.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings.YII2_API_BASE_URL  # https://www.sammu.uz/uz/api
        self.token = settings.YII2_API_TOKEN.get_secret_value()
        self.timeout = 30.0

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)

    def _params(self, api_type: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"type": api_type, "token": self.token}
        if extra:
            params.update(extra)
        return params

    def _user_from_batch(self, data: dict[str, Any]) -> User:
        """Map batch-profile-photos record → domain User."""
        return User(
            id=int(data["user_id"]),
            full_name=data.get("full_name", ""),
            role=Role.TEACHER,  # batch API returns staff/teachers only
            group_id=None,
            department_id=None,
            faculty_id=None,
            photo_url=data.get("photo_url"),
            email=None,
            phone=None,
            is_active=True,
        )

    async def list_users(
        self,
        *,
        role: str | None = None,
        updated_after: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> Sequence[User]:
        """Fetch staff users via batch-profile-photos.

        sammu.uz returns all records in one response — limit/offset applied client-side.
        """
        items = await self._fetch_batch()
        sliced = items[offset: offset + limit]
        return [self._user_from_batch(item) for item in sliced]

    async def list_all_users(self) -> Sequence[User]:
        """Fetch complete user list in one call (preferred for enrollment)."""
        items = await self._fetch_batch()
        logger.info("fetched users from Yii2", count=len(items))
        return [self._user_from_batch(item) for item in items]

    async def _fetch_batch(self) -> list[dict[str, Any]]:
        async with self._client() as client:
            response = await client.get(self.base_url, params=self._params("batch-profile-photos"))
            response.raise_for_status()
            data = response.json()
        if not data.get("ok"):
            logger.warning("batch-profile-photos returned ok=false", detail=data)
            return []
        return data.get("result", [])

    async def get_user(self, user_id: int) -> User | None:
        """Single user lookup — filters from batch response."""
        users = await self.list_all_users()
        for u in users:
            if u.id == user_id:
                return u
        return None

    async def list_faculties(self) -> Sequence[Yii2Faculty]:
        return []

    async def list_departments(self) -> Sequence[Yii2Department]:
        return []

    async def list_groups(self) -> Sequence[Yii2Group]:
        return []

    async def download_photo(self, photo_url: str) -> bytes:
        """Download photo from sammu.uz. Appends token param — required for file access."""
        # Append token to URL (sammu.uz file/download requires authentication)
        sep = "&" if "?" in photo_url else "?"
        url = f"{photo_url}{sep}token={self.token}"

        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=30.0,
                    follow_redirects=True,
                    http2=False,
                ) as client:
                    response = await client.get(url)
                    response.raise_for_status()
                    content = response.content
                    # Verify we got an image, not an HTML error page
                    if content[:6] in (b"<html>", b"<!DOC", b"\xff\xd8\xff"):
                        pass  # JPEG starts with \xff\xd8\xff — OK
                    if content[:1] == b"<":
                        raise ValueError("photo URL returned HTML instead of image")
                    return content
            except (httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadError,
                    ValueError) as exc:
                last_exc = exc
                await asyncio.sleep(1 + attempt)
        raise last_exc or RuntimeError("download_photo: all retries failed")

    async def push_visit(
        self,
        user_id: int,
        camera_id: int,
        visit_type: int = 1,
        threshold: float | None = None,
        timestamp: int | None = None,
    ) -> bool:
        """POST attendance visit to sammu.uz visit-api. visit_type: 1=In, 2=Out."""
        form: dict[str, Any] = {
            "user_id": user_id,
            "camera_id": camera_id,
            "type": visit_type,
        }
        if threshold is not None:
            form["threshold"] = threshold
        if timestamp is not None:
            form["time"] = timestamp

        async with self._client() as client:
            response = await client.post(
                self.base_url, params=self._params("visit-api"), data=form
            )
            response.raise_for_status()
            result = response.json()

        ok = result.get("ok", False)
        if not ok:
            logger.warning("visit-api returned ok=false", user_id=user_id, detail=result)
        return ok


__all__ = ["Yii2HttpClient"]
