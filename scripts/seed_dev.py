"""Seed development data: faculties, departments, groups, default camera.

Run: uv run python scripts/seed_dev.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "apps" / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from loguru import logger  # noqa: E402
from sqlalchemy import select  # noqa: E402

from infrastructure.db import (  # noqa: E402
    CameraModel,
    DepartmentModel,
    FacultyModel,
    GroupModel,
    session_scope,
)


async def seed_faculties_departments_groups() -> None:
    """Seed minimal org structure."""
    async with session_scope() as session:
        for fid, name in [
            (1, "Informatika texnologiyalari"),
            (2, "Fizika-matematika"),
            (3, "Filologiya"),
        ]:
            if not await session.get(FacultyModel, fid):
                session.add(FacultyModel(id=fid, name_uz=name))

        for did, fid, name in [
            (1, 1, "Dasturiy injiniring"),
            (2, 1, "Kompyuter ilmlari"),
            (3, 2, "Amaliy matematika"),
        ]:
            if not await session.get(DepartmentModel, did):
                session.add(DepartmentModel(id=did, faculty_id=fid, name_uz=name))

        for gid, did, name in [
            (101, 1, "PI-3-21"),
            (102, 1, "PI-2-22"),
            (103, 2, "KI-3-21"),
        ]:
            if not await session.get(GroupModel, gid):
                session.add(GroupModel(id=gid, department_id=did, name=name, year=3))

    logger.info("seeded faculties / departments / groups")


async def seed_camera() -> None:
    """Seed default camera."""
    async with session_scope() as session:
        result = await session.execute(select(CameraModel).where(CameraModel.id == 1))
        if not result.scalar_one_or_none():
            session.add(
                CameraModel(
                    id=1,
                    name="Asosiy darvoza",
                    location="Main entrance",
                    rtsp_url="rtsp://localhost:554/stream",
                    status="active",
                )
            )
    logger.info("seeded default camera")


async def main() -> int:
    logger.info("starting seed_dev")
    await seed_faculties_departments_groups()
    await seed_camera()
    logger.info("seed_dev complete")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
