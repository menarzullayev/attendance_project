"""Initial bulk sync from Yii2 master → Edge DB.

Run once after fresh install:
  uv run python scripts/initial_sync.py [--limit 1000]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "apps" / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import httpx  # noqa: E402
from loguru import logger  # noqa: E402

from config.settings import get_settings  # noqa: E402
from infrastructure.db import (  # noqa: E402
    DepartmentModel,
    FacultyModel,
    GroupModel,
    UserModel,
    session_scope,
)


async def fetch_paginated(
    client: httpx.AsyncClient, path: str, limit: int = 100
) -> list[dict]:
    """Fetch all items from a paginated Yii2 endpoint."""
    items: list[dict] = []
    offset = 0
    while True:
        response = await client.get(path, params={"limit": limit, "offset": offset})
        response.raise_for_status()
        data = response.json()
        page = data.get("items", [])
        items.extend(page)
        pagination = data.get("pagination", {})
        if not pagination.get("has_next"):
            break
        offset += limit
    return items


async def sync_faculties(client: httpx.AsyncClient) -> int:
    items = (await client.get("/api/v1/faculties")).json().get("items", [])
    async with session_scope() as session:
        for item in items:
            existing = await session.get(FacultyModel, item["id"])
            if existing:
                existing.name_uz = item["name_uz"]
            else:
                session.add(
                    FacultyModel(
                        id=item["id"],
                        name_uz=item["name_uz"],
                        name_ru=item.get("name_ru"),
                        name_en=item.get("name_en"),
                        code=item.get("code"),
                    )
                )
    return len(items)


async def sync_departments(client: httpx.AsyncClient) -> int:
    items = (await client.get("/api/v1/departments")).json().get("items", [])
    async with session_scope() as session:
        for item in items:
            existing = await session.get(DepartmentModel, item["id"])
            if existing:
                existing.name_uz = item["name_uz"]
            else:
                session.add(
                    DepartmentModel(
                        id=item["id"],
                        faculty_id=item["faculty_id"],
                        name_uz=item["name_uz"],
                        code=item.get("code"),
                    )
                )
    return len(items)


async def sync_groups(client: httpx.AsyncClient) -> int:
    items = (await client.get("/api/v1/groups")).json().get("items", [])
    async with session_scope() as session:
        for item in items:
            existing = await session.get(GroupModel, item["id"])
            if not existing:
                session.add(
                    GroupModel(
                        id=item["id"],
                        department_id=item["department_id"],
                        name=item["name"],
                        year=item.get("year"),
                        academic_year=item.get("academic_year"),
                    )
                )
    return len(items)


async def sync_users(client: httpx.AsyncClient, limit: int) -> int:
    items = await fetch_paginated(client, "/api/v1/users", limit=limit)
    async with session_scope() as session:
        for item in items:
            existing = await session.get(UserModel, item["id"])
            if existing:
                existing.full_name = item["full_name"]
                existing.role = item["role"]
                existing.photo_url = item.get("photo_url")
                existing.is_active = item.get("is_active", True)
            else:
                session.add(
                    UserModel(
                        id=item["id"],
                        full_name=item["full_name"],
                        role=item["role"],
                        group_id=item.get("group_id"),
                        department_id=item.get("department_id"),
                        faculty_id=item.get("faculty_id"),
                        photo_url=item.get("photo_url"),
                        email=item.get("email"),
                        phone=item.get("phone"),
                        is_active=item.get("is_active", True),
                    )
                )
    return len(items)


async def main(limit: int) -> int:
    settings = get_settings()
    headers = {
        "Authorization": f"Bearer {settings.YII2_API_TOKEN.get_secret_value()}"
    }
    logger.bind(base_url=settings.YII2_API_BASE_URL).info("starting initial sync")

    async with httpx.AsyncClient(
        base_url=settings.YII2_API_BASE_URL, headers=headers, timeout=30.0
    ) as client:
        fac = await sync_faculties(client)
        logger.info("synced faculties", count=fac)
        dep = await sync_departments(client)
        logger.info("synced departments", count=dep)
        grp = await sync_groups(client)
        logger.info("synced groups", count=grp)
        usr = await sync_users(client, limit)
        logger.info("synced users", count=usr)

    logger.info(
        "initial sync complete",
        faculties=fac,
        departments=dep,
        groups=grp,
        users=usr,
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.limit)))
