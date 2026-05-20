"""Mock sammu.uz Yii2 API server for development.

Run: uv run python tools/mock_yii2_server.py --port 9999
"""

from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta

from fastapi import FastAPI, HTTPException, Query
from loguru import logger
from pydantic import BaseModel

app = FastAPI(title="Mock Yii2 API", version="mock-1.0")

# ─── Fake data ───

UZBEK_FIRST = [
    "Akmal", "Bahodir", "Sherzod", "Jasur", "Aziza", "Madina", "Dilnoza",
    "Nilufar", "Otabek", "Sardor", "Saodat", "Munisa", "Ruslan", "Kamola",
]
UZBEK_LAST = [
    "Aliyev", "Karimov", "Yusupov", "Toirov", "Saidov", "Nazarov", "Rahimov",
    "Akbarov", "Bekmuradov", "Tursunov", "Iskandarov", "Mirzayev",
]
UZBEK_MIDDLE = ["Bahodirovich", "Sherali o'g'li", "Karimovich", "Saidovich"]

FACULTIES = [
    {"id": 1, "name_uz": "Informatika texnologiyalari", "name_ru": "ИТ", "code": "IT"},
    {"id": 2, "name_uz": "Fizika-matematika", "name_ru": "Физмат", "code": "PM"},
    {"id": 3, "name_uz": "Filologiya", "name_ru": "Филология", "code": "PHIL"},
    {"id": 4, "name_uz": "Iqtisodiyot", "name_ru": "Экономика", "code": "ECON"},
    {"id": 5, "name_uz": "Tarix", "name_ru": "История", "code": "HIST"},
]

DEPARTMENTS = [
    {"id": 1, "faculty_id": 1, "name_uz": "Dasturiy injiniring", "code": "PI"},
    {"id": 2, "faculty_id": 1, "name_uz": "Kompyuter ilmlari", "code": "KI"},
    {"id": 3, "faculty_id": 1, "name_uz": "Sun'iy intellekt", "code": "AI"},
    {"id": 4, "faculty_id": 2, "name_uz": "Amaliy matematika", "code": "AM"},
    {"id": 5, "faculty_id": 2, "name_uz": "Fizika", "code": "FIZ"},
]

GROUPS = []
for dept in DEPARTMENTS:
    for year in range(1, 5):
        GROUPS.append(
            {
                "id": dept["id"] * 100 + year,
                "department_id": dept["id"],
                "name": f"{dept['code']}-{year}-21",
                "year": year,
                "academic_year": "2024-2025",
            }
        )


def _generate_users(count: int = 200) -> list[dict]:
    """Generate fake students + teachers."""
    users = []
    user_id = 10000
    for _ in range(count):
        first = random.choice(UZBEK_FIRST)
        last = random.choice(UZBEK_LAST)
        middle = random.choice(UZBEK_MIDDLE)
        role = random.choices(["student", "teacher", "admin"], weights=[80, 18, 2])[0]

        group_id = random.choice(GROUPS)["id"] if role == "student" else None
        dept_id = (
            next((g["department_id"] for g in GROUPS if g["id"] == group_id), None)
            if group_id
            else random.choice(DEPARTMENTS)["id"]
        )
        faculty_id = next(
            (d["faculty_id"] for d in DEPARTMENTS if d["id"] == dept_id), 1
        )

        users.append(
            {
                "id": user_id,
                "external_id": str(user_id),
                "full_name": f"{last} {first} {middle}",
                "first_name": first,
                "last_name": last,
                "middle_name": middle,
                "role": role,
                "faculty_id": faculty_id,
                "department_id": dept_id,
                "group_id": group_id,
                "photo_url": f"https://i.pravatar.cc/256?u={user_id}",
                "email": f"{first.lower()}.{last.lower()}@sammu.uz",
                "phone": f"+9989{random.randint(10000000, 99999999)}",
                "created_at": (datetime.utcnow() - timedelta(days=random.randint(30, 1000))).isoformat() + "Z",
                "updated_at": datetime.utcnow().isoformat() + "Z",
                "is_active": True,
            }
        )
        user_id += 1
    return users


USERS = _generate_users(200)


# ─── Models ───


class Pagination(BaseModel):
    total: int
    limit: int
    offset: int
    has_next: bool


class UsersResponse(BaseModel):
    items: list[dict]
    pagination: Pagination


# ─── Endpoints ───


@app.get("/api/v1/users", response_model=UsersResponse)
async def list_users(
    role: str | None = None,
    faculty_id: int | None = None,
    department_id: int | None = None,
    group_id: int | None = None,
    updated_after: datetime | None = None,
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
) -> UsersResponse:
    filtered = USERS
    if role:
        filtered = [u for u in filtered if u["role"] == role]
    if faculty_id is not None:
        filtered = [u for u in filtered if u["faculty_id"] == faculty_id]
    if department_id is not None:
        filtered = [u for u in filtered if u["department_id"] == department_id]
    if group_id is not None:
        filtered = [u for u in filtered if u["group_id"] == group_id]

    paginated = filtered[offset : offset + limit]
    return UsersResponse(
        items=paginated,
        pagination=Pagination(
            total=len(filtered),
            limit=limit,
            offset=offset,
            has_next=offset + limit < len(filtered),
        ),
    )


@app.get("/api/v1/users/{user_id}")
async def get_user(user_id: int) -> dict:
    for u in USERS:
        if u["id"] == user_id:
            return u
    raise HTTPException(404, "user_not_found")


@app.get("/api/v1/faculties")
async def list_faculties() -> dict:
    return {"items": FACULTIES}


@app.get("/api/v1/departments")
async def list_departments() -> dict:
    return {"items": DEPARTMENTS}


@app.get("/api/v1/groups")
async def list_groups() -> dict:
    return {"items": GROUPS}


class BatchEvent(BaseModel):
    event_id: str
    user_id: int
    seen_at: str
    camera_id: int
    confidence: float
    snapshot_url: str | None = None


class BatchRequest(BaseModel):
    events: list[BatchEvent]


@app.post("/api/v1/attendance/events/batch")
async def receive_batch(payload: BatchRequest) -> dict:
    logger.bind(count=len(payload.events)).info("received batch from edge")
    return {
        "accepted": len(payload.events),
        "duplicate": 0,
        "rejected": 0,
        "errors": [],
    }


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "mock-yii2"}


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9999)
    parser.add_argument("--host", default="0.0.0.0")  # noqa: S104
    args = parser.parse_args()

    logger.bind(port=args.port).info("starting mock Yii2 server")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
