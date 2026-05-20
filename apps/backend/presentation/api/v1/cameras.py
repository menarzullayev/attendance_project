"""Camera management endpoints — list, get, CRUD (admin only)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from domain.entities import Role
from infrastructure.db import CameraModel, get_db
from presentation.middleware import CurrentUser, require_min_role

router = APIRouter()


class CameraOut(BaseModel):
    id: int
    name: str
    location: str
    rtsp_url: str
    status: str
    last_seen: datetime | None = None
    created_at: datetime


class CameraIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    location: str = Field(min_length=1, max_length=255)
    rtsp_url: str = Field(min_length=1)
    status: str = "active"


class CameraListResponse(BaseModel):
    items: list[CameraOut]
    total: int


@router.get("", response_model=CameraListResponse)
async def list_cameras(
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
) -> CameraListResponse:
    """List all cameras (dept_head+)."""
    rows = (await db.execute(select(CameraModel).order_by(CameraModel.id))).scalars().all()
    return CameraListResponse(
        items=[_camera_dto(c) for c in rows],
        total=len(rows),
    )


@router.get("/{camera_id}", response_model=CameraOut)
async def get_camera(
    camera_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.DEPT_HEAD))],
) -> CameraOut:
    cam = await db.get(CameraModel, camera_id)
    if cam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")
    return _camera_dto(cam)


@router.post("", response_model=CameraOut, status_code=status.HTTP_201_CREATED)
async def create_camera(
    payload: CameraIn,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.ADMIN))],
) -> CameraOut:
    """Create new camera (admin+)."""
    cam = CameraModel(
        name=payload.name,
        location=payload.location,
        rtsp_url=payload.rtsp_url,
        status=payload.status,
    )
    db.add(cam)
    await db.commit()
    await db.refresh(cam)
    return _camera_dto(cam)


@router.put("/{camera_id}", response_model=CameraOut)
async def update_camera(
    camera_id: int,
    payload: CameraIn,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.ADMIN))],
) -> CameraOut:
    cam = await db.get(CameraModel, camera_id)
    if cam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")
    cam.name = payload.name
    cam.location = payload.location
    cam.rtsp_url = payload.rtsp_url
    cam.status = payload.status
    await db.commit()
    await db.refresh(cam)
    return _camera_dto(cam)


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_camera(
    camera_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _user: Annotated[CurrentUser, Depends(require_min_role(Role.SUPER_ADMIN))],
) -> None:
    cam = await db.get(CameraModel, camera_id)
    if cam is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Camera not found")
    await db.delete(cam)
    await db.commit()


def _camera_dto(c: CameraModel) -> CameraOut:
    return CameraOut(
        id=c.id,
        name=c.name,
        location=c.location,
        rtsp_url=c.rtsp_url,
        status=c.status,
        last_seen=c.last_seen,
        created_at=c.created_at,
    )
