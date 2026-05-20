"""Seed development data: faculties, departments, groups, users.

Run: uv run python scripts/seed_dev.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# Add apps/backend to path
BACKEND_DIR = Path(__file__).resolve().parent.parent / "apps" / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from loguru import logger  # noqa: E402
from sqlalchemy import select  # noqa: E402

from infrastructure.db import (  # noqa: E402
    AuthUserModel,
    CameraModel,
    DepartmentModel,
    FacultyModel,
    GroupModel,
    UserModel,
    session_scope,
)


async def seed_faculties_departments_groups() -> None:
    """Seed minimal Yii2 structure."""
    async with session_scope() as session:
        # Faculties
        for fid, name in [
            (1, "Informatika texnologiyalari"),
            (2, "Fizika-matematika"),
            (3, "Filologiya"),
        ]:
            existing = await session.get(FacultyModel, fid)
            if not existing:
                session.add(FacultyModel(id=fid, name_uz=name))

        # Departments
        for did, fid, name in [
            (1, 1, "Dasturiy injiniring"),
            (2, 1, "Kompyuter ilmlari"),
            (3, 2, "Amaliy matematika"),
        ]:
            existing = await session.get(DepartmentModel, did)
            if not existing:
                session.add(DepartmentModel(id=did, faculty_id=fid, name_uz=name))

        # Groups
        for gid, did, name in [
            (101, 1, "PI-3-21"),
            (102, 1, "PI-2-22"),
            (103, 2, "KI-3-21"),
        ]:
            existing = await session.get(GroupModel, gid)
            if not existing:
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


async def seed_admin_user() -> None:
    """Bootstrap admin user."""
    from passlib.context import CryptContext

    pwd = CryptContext(schemes=["bcrypt"]).hash("Test1234!")

    async with session_scope() as session:
        result = await session.execute(
            select(AuthUserModel).where(AuthUserModel.email == "admin@local.dev")
        )
        if not result.scalar_one_or_none():
            session.add(
                AuthUserModel(
                    email="admin@local.dev",
                    password_hash=pwd,
                    role="super_admin",
                    is_active=True,
                )
            )
    logger.info("seeded admin@local.dev / Test1234!")


async def main() -> int:
    logger.info("starting seed_dev")
    await seed_faculties_departments_groups()
    await seed_camera()
    try:
        await seed_admin_user()
    except ImportError:
        logger.warning("passlib not installed; skipping admin user seed")
    logger.info("seed_dev complete")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
