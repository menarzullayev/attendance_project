"""Faculty / Department / Group endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from infrastructure.db import DepartmentModel, FacultyModel, GroupModel, get_db

router = APIRouter()


class FacultyOut(BaseModel):
    id: int
    name_uz: str
    name_ru: str | None = None
    name_en: str | None = None
    code: str | None = None


class DepartmentOut(BaseModel):
    id: int
    faculty_id: int
    name_uz: str
    code: str | None = None


class GroupOut(BaseModel):
    id: int
    department_id: int
    name: str
    year: int | None = None
    academic_year: str | None = None


@router.get("/faculties", response_model=list[FacultyOut])
async def list_faculties(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[FacultyOut]:
    rows = (await db.execute(select(FacultyModel).order_by(FacultyModel.id))).scalars().all()
    return [
        FacultyOut(
            id=f.id,
            name_uz=f.name_uz,
            name_ru=f.name_ru,
            name_en=f.name_en,
            code=f.code,
        )
        for f in rows
    ]


@router.get("/departments", response_model=list[DepartmentOut])
async def list_departments(
    db: Annotated[AsyncSession, Depends(get_db)],
    faculty_id: int | None = None,
) -> list[DepartmentOut]:
    stmt = select(DepartmentModel)
    if faculty_id is not None:
        stmt = stmt.where(DepartmentModel.faculty_id == faculty_id)
    rows = (await db.execute(stmt.order_by(DepartmentModel.id))).scalars().all()
    return [
        DepartmentOut(
            id=d.id,
            faculty_id=d.faculty_id,
            name_uz=d.name_uz,
            code=d.code,
        )
        for d in rows
    ]


@router.get("/groups", response_model=list[GroupOut])
async def list_groups(
    db: Annotated[AsyncSession, Depends(get_db)],
    department_id: int | None = None,
) -> list[GroupOut]:
    stmt = select(GroupModel)
    if department_id is not None:
        stmt = stmt.where(GroupModel.department_id == department_id)
    rows = (await db.execute(stmt.order_by(GroupModel.id))).scalars().all()
    return [
        GroupOut(
            id=g.id,
            department_id=g.department_id,
            name=g.name,
            year=g.year,
            academic_year=g.academic_year,
        )
        for g in rows
    ]
