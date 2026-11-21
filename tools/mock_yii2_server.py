"""Mock sammu.uz Yii2 API server for development.

Run: uv run python tools/mock_yii2_server.py --port 9999
"""

from __future__ import annotations

import argparse
import os
import random
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Query
from fastapi.responses import FileResponse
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
    """Legacy batch endpoint (kept for backward compatibility with old
    worker-sync versions). New code uses the sammu.uz-shaped endpoints
    below.
    """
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


# ─── sammu.uz-shaped endpoints (mirror docs/api_guide.md) ───
#
# Real sammu.uz exposes a single dispatcher at `/uz/api?type=...` rather
# than RESTful sub-paths. We mirror that here so worker-sync can be
# pointed at the mock with NO code change between dev and prod.

EXPECTED_TOKEN = os.getenv("YII2_API_TOKEN", "mock_token_dev")

# Photos are served by this mock itself (real sammu.uz hosts them on
# their own CDN). The local files come from `test_data/workers/<Name>/`.
# Using local photos means sync_users gets a real face → real embedding.
_WORKERS_DIR = (
    Path(__file__).resolve().parent.parent / "test_data" / "workers"
)


def _first_photo_for(name: str) -> str | None:
    folder = _WORKERS_DIR / name
    if not folder.exists():
        return None
    for f in sorted(folder.iterdir()):
        if f.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            return f.name
    return None


# Stable fake worker list — same names/pinfls every restart so embeddings
# stay valid across reseeds. Photos point at THIS mock's own /file/download
# endpoint so the round-trip works fully offline.
def _make_worker(pinfl: str, user_id: int, full_name: str, folder: str) -> dict | None:
    photo = _first_photo_for(folder)
    if photo is None:
        return None
    return {
        "pinfl": pinfl,
        "user_id": user_id,
        "full_name": full_name,
        # The mock serves this from test_data/workers/<folder>/<filename>
        "photo_url": f"http://localhost:9999/file/download?folder={folder}&filename={photo}",
    }


MOCK_WORKERS = [
    w for w in (
        _make_worker("31415926535897", 1001, "Saidakbar Narzullaev", "Saidakbar"),
        _make_worker("27182818284590", 1002, "Davron Aliyev", "Davron"),
        _make_worker("16180339887498", 1003, "Jamshid Toirov", "Jamshid"),
    ) if w is not None
]

# In-memory log of accepted visit events — lets E2E tests assert
_VISITS_LOG: list[dict] = []


@app.get("/uz/api")
async def sammu_api_get(
    type: str = Query(...),
    token: str = Query(...),
) -> dict:
    """Dispatcher for sammu.uz-style GET endpoints (`?type=…`)."""
    if token != EXPECTED_TOKEN:
        raise HTTPException(status_code=401, detail="bad token")
    if type == "batch-profile-photos":
        logger.bind(workers=len(MOCK_WORKERS)).info("batch-profile-photos served")
        return {"ok": True, "result": MOCK_WORKERS}
    raise HTTPException(status_code=400, detail="api-type-not-found")


@app.post("/uz/api")
async def sammu_api_post(
    type: str = Query(...),
    token: str = Query(...),
    user_id: int = Form(...),
    camera_id: int = Form(...),
    threshold: float = Form(0.0),
    type_field: int = Form(1, alias="type"),  # `type` is reserved on query
    time: int = Form(0),
) -> dict:
    """Dispatcher for sammu.uz-style POST `visit-api`.

    Body MUST be `application/x-www-form-urlencoded`, exactly as the real
    Yii2 controller expects. A JSON body would be a 4xx in production.
    """
    if token != EXPECTED_TOKEN:
        raise HTTPException(status_code=401, detail="bad token")
    if type != "visit-api":
        raise HTTPException(status_code=400, detail="api-type-not-found")

    record = {
        "user_id": user_id,
        "camera_id": camera_id,
        "threshold": threshold,
        "type": type_field,
        "time": time,
    }
    _VISITS_LOG.append(record)
    logger.bind(**record).info("visit recorded")
    return {"ok": True, "result": "Success"}


@app.get("/file/download")
async def file_download(folder: str, filename: str):
    """Serve worker photos from test_data/workers/<folder>/<filename>.

    Mirrors sammu.uz's photo-hosting URL shape (`/file/download?type=…&folder=…&filename=…`).
    Real prod URLs hit sammu.uz's CDN; here we serve straight from disk
    so sync_users can complete fully offline.
    """
    safe_folder = Path(folder).name  # strip any traversal
    safe_filename = Path(filename).name
    path = _WORKERS_DIR / safe_folder / safe_filename
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(str(path))


@app.get("/uz/api/_debug/visits")
async def debug_visits() -> dict:
    """Test helper — return everything POSTed to visit-api so far.

    Not part of the real sammu.uz API; only the mock exposes this.
    """
    return {"count": len(_VISITS_LOG), "visits": _VISITS_LOG}


@app.post("/uz/api/_debug/visits/clear")
async def debug_visits_clear() -> dict:
    _VISITS_LOG.clear()
    return {"cleared": True}


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9999)
    parser.add_argument("--host", default="0.0.0.0")  # noqa: S104
    args = parser.parse_args()

    logger.bind(port=args.port).info("starting mock Yii2 server")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
