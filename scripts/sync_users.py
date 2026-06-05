"""Pull workers + photos from sammu.uz `batch-profile-photos` endpoint and
enrol them into our local `users` + `user_embeddings` tables.

Replaces the dev-only `scripts/enroll_workers.py` (which used local
`test_data/workers/<Name>/*.jpg`) for production deployments.

API contract (per docs/api_guide.md):

    GET https://www.sammu.uz/uz/api?type=batch-profile-photos&token=<TOKEN>
    →   {"ok": true, "result": [
            {"pinfl": "12345678901234",
             "full_name": "Eshmatov Toshmat",
             "photo_url": "https://www.sammu.uz/file/..."},
            ...
        ]}

The downstream mapping into our schema:

    sammu.uz                  →   our DB
    --------------------          ---------------------------------
    pinfl                         users.pinfl   (unique)
    full_name                     users.full_name
    photo_url                     users.photo_url + 1 row in
                                  user_embeddings (with the embedding)
    (server integer user id)      users.sammu_user_id  (required for
                                  the visit-api POST body — populated
                                  when the API later returns it; see
                                  --sammu-id-map for the dev path)

Run:
    bash scripts/run_with_gpu.sh .venv/bin/python scripts/sync_users.py
    bash scripts/run_with_gpu.sh .venv/bin/python scripts/sync_users.py --dry-run
    bash scripts/run_with_gpu.sh .venv/bin/python scripts/sync_users.py \
        --endpoint http://localhost:9999/uz/api --token $YII2_API_TOKEN
"""

from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path

import cv2
import httpx
import numpy as np
import psycopg
from loguru import logger

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "worker-ai"))
sys.path.insert(0, str(ROOT))

from pipeline import FacePipeline  # noqa: E402


DEFAULT_ENDPOINT = os.getenv(
    "YII2_API_BASE_URL", "https://www.sammu.uz/uz/api"
)
DEFAULT_TOKEN = os.getenv("YII2_API_TOKEN", "")


def _conninfo() -> str:
    return (
        f"host={os.getenv('DB_HOST', 'localhost')} "
        f"port={os.getenv('DB_PORT', '5434')} "
        f"dbname={os.getenv('DB_NAME', 'attendance')} "
        f"user={os.getenv('DB_USER', 'attendance_dev')} "
        f"password={os.getenv('DB_PASSWORD', 'devpass')}"
    )


def _to_vec(arr: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in arr) + "]"


# ─── HTTP fetchers ───


def fetch_batch_photos(endpoint: str, token: str, timeout: float = 30.0) -> list[dict]:
    """GET batch-profile-photos. Returns the `result` array.

    Per docs/api_guide.md the API expects `?type=batch-profile-photos&token=…`
    in the query string (NOT in headers).
    """
    params = {"type": "batch-profile-photos", "token": token}
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        r = client.get(endpoint, params=params)
        r.raise_for_status()
        data = r.json()
    if not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError(f"unexpected response shape: {data!r}")
    result = data.get("result", [])
    if not isinstance(result, list):
        raise RuntimeError(f"expected result=list, got {type(result).__name__}")
    return result


def fetch_image(url: str, timeout: float = 15.0, token: str | None = None) -> np.ndarray | None:
    """Download an image URL and decode to BGR numpy. Returns None on any error
    (network, bad bytes, undecodable).

    sammu.uz profile photos are behind session auth, but after FileController.php
    was patched (2026-05-21) they can be downloaded by appending
    `&token=$YII2_API_TOKEN` to the URL — same token used by the API.
    """
    if token:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}token={token}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            r = client.get(url)
            r.raise_for_status()
            data = r.content
    except httpx.HTTPError as exc:
        logger.warning(f"image fetch failed ({url[:60]}…): {exc}")
        return None
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return img


# ─── DB upsert ───


def upsert_user(
    conn: psycopg.Connection,
    *,
    pinfl: str,
    full_name: str,
    photo_url: str,
    sammu_user_id: int | None = None,
    role: str = "employee",
) -> int:
    """INSERT or UPDATE a user keyed on `pinfl`. Returns local users.id."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users
                (pinfl, sammu_user_id, full_name, role, photo_url, is_active)
            VALUES (%s, %s, %s, %s, %s, true)
            ON CONFLICT (pinfl) DO UPDATE
                SET full_name     = EXCLUDED.full_name,
                    photo_url     = EXCLUDED.photo_url,
                    sammu_user_id = COALESCE(EXCLUDED.sammu_user_id, users.sammu_user_id)
            RETURNING id
            """,
            (pinfl, sammu_user_id, full_name, role, photo_url),
        )
        row = cur.fetchone()
        conn.commit()
        return int(row[0])  # type: ignore[index]


def upsert_embedding(
    conn: psycopg.Connection,
    *,
    user_id: int,
    embedding: np.ndarray,
    source_url: str,
    detection_score: float,
    detection_model: str,
    recognition_model: str,
) -> None:
    """Insert ONE embedding row keyed on (user_id, source_url) — idempotent."""
    vec = _to_vec(embedding)
    filename = source_url.rsplit("/", 1)[-1][:255]
    with conn.cursor() as cur:
        # Dedupe by source_path: if the same URL was embedded before, skip
        cur.execute(
            "SELECT 1 FROM user_embeddings WHERE user_id = %s AND source_path = %s",
            (user_id, source_url),
        )
        if cur.fetchone() is not None:
            return
        cur.execute(
            """
            INSERT INTO user_embeddings
                (user_id, embedding, source_path, source_filename,
                 detection_score, detection_model, recognition_model)
            VALUES (%s, %s::vector, %s, %s, %s, %s, %s)
            """,
            (
                user_id, vec, source_url, filename,
                detection_score, detection_model, recognition_model,
            ),
        )
        conn.commit()


# ─── Driver ───


def get_existing_pinfls(conn: psycopg.Connection) -> set[str]:
    """Return the set of pinfls already enrolled (with at least 1 embedding)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT u.pinfl
            FROM users u
            JOIN user_embeddings e ON e.user_id = u.id
            WHERE u.pinfl IS NOT NULL
            """
        )
        return {row[0] for row in cur.fetchall()}


def update_sammu_user_ids(
    conn: psycopg.Connection, workers: list[dict]
) -> int:
    """Batch-update sammu_user_id for workers that already exist but lack it."""
    updated = 0
    for w in workers:
        pinfl = str(w.get("pinfl") or "").strip()
        uid = w.get("user_id")
        if not pinfl or not uid:
            continue
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET sammu_user_id=%s WHERE pinfl=%s AND sammu_user_id IS NULL",
                (int(uid), pinfl),
            )
            updated += cur.rowcount
    conn.commit()
    return updated


def sync(
    endpoint: str,
    token: str,
    *,
    dry_run: bool = False,
    limit: int | None = None,
    incremental: bool = True,
) -> dict:
    """Sync workers from sammu.uz.

    Incremental mode (default, recommended):
      - Fetches full worker list from the API.
      - Queries DB for pinfls that already have embeddings.
      - Only downloads photos and runs FacePipeline for NEW workers.
      - Existing workers: only sammu_user_id is updated if missing (cheap SQL).
      - Result: typical runtime <10s when no new workers were added.

    Full mode (--no-incremental):
      - Processes every worker regardless of DB state.
      - ~10 minutes for 2365 workers.
    """
    det = os.getenv("DETECTION_MODEL", "yolov11n-face")
    rec = os.getenv("RECOGNITION_MODEL", "arcface_r50")

    logger.info(f"fetching workers from {endpoint}")
    all_workers = fetch_batch_photos(endpoint, token)
    logger.info(f"received {len(all_workers)} workers from server")
    if limit:
        all_workers = all_workers[:limit]

    stats = {
        "received": len(all_workers),
        "new_enrolled": 0,
        "existing_updated": 0,
        "users_upserted": 0,
        "photos_embedded": 0,
        "skipped_no_face": 0,
        "skipped_no_photo": 0,
        "skipped_dryrun": 0,
    }

    conn = psycopg.connect(_conninfo()) if not dry_run else None
    try:
        if incremental and conn is not None:
            existing = get_existing_pinfls(conn)
            new_workers = [
                w for w in all_workers
                if str(w.get("pinfl") or "").strip()                              # bo'sh pinfl skip
                and str(w.get("pinfl") or "").strip() not in existing             # allaqachon DBda bor
                and "user-not-found" not in str(w.get("photo_url") or "")        # stub rasm skip
            ]
            existing_workers = [
                w for w in all_workers
                if str(w.get("pinfl") or "").strip() in existing
            ]
            logger.info(
                f"incremental: {len(new_workers)} new, "
                f"{len(existing_workers)} existing (sammu_user_id update only)"
            )
            n_updated = update_sammu_user_ids(conn, existing_workers)
            stats["existing_updated"] = n_updated
            workers = new_workers
        else:
            workers = all_workers

        if not workers:
            logger.info("no new workers to process — done")
            return stats

        # Only load FacePipeline if there are new workers to embed
        pipeline = FacePipeline()
        pipeline.warmup()
    except Exception:
        if conn:
            conn.close()
        raise

    try:
        for idx, w in enumerate(workers, 1):
            pinfl = str(w.get("pinfl", "")).strip()
            full_name = str(w.get("full_name", "")).strip()
            photo_url = str(w.get("photo_url", "")).strip()
            sammu_uid = w.get("sammu_user_id") or w.get("user_id")
            if idx % 100 == 0:
                logger.info(f"Progress: {idx}/{len(workers)}  enrolled={stats['users_upserted']}  no_face={stats['skipped_no_face']}")
            if not pinfl or not full_name or not photo_url:
                logger.warning(f"skip — incomplete row: {w}")
                continue

            img = fetch_image(photo_url, token=token)
            if img is None:
                stats["skipped_no_photo"] += 1
                logger.warning(f"photo download failed: {full_name}")
                continue

            faces = pipeline.analyze(img)
            if not faces:
                logger.warning(f"no face in {pinfl} ({full_name})")
                stats["skipped_no_face"] += 1
                continue
            best = max(faces, key=lambda f: f.detection_score)
            if best.embedding is None:
                stats["skipped_no_face"] += 1
                continue

            if dry_run:
                logger.info(
                    f"DRY  {pinfl}  {full_name[:30]:30s}  "
                    f"face_score={best.detection_score:.2f}"
                )
                stats["skipped_dryrun"] += 1
                continue

            assert conn is not None
            user_id = upsert_user(
                conn,
                pinfl=pinfl,
                full_name=full_name,
                photo_url=photo_url,
                sammu_user_id=int(sammu_uid) if sammu_uid is not None else None,
            )
            upsert_embedding(
                conn,
                user_id=user_id,
                embedding=best.embedding,
                source_url=photo_url,
                detection_score=best.detection_score,
                detection_model=det,
                recognition_model=rec,
            )
            stats["users_upserted"] += 1
            stats["photos_embedded"] += 1
            logger.info(
                f"OK   pinfl={pinfl}  id={user_id}  {full_name[:30]:30s}  "
                f"face_score={best.detection_score:.2f}"
            )
    finally:
        if conn is not None:
            conn.close()

    return stats


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT,
                        help=f"sammu.uz API base (default: {DEFAULT_ENDPOINT})")
    parser.add_argument("--token", default=DEFAULT_TOKEN,
                        help="$YII2_API_TOKEN")
    parser.add_argument("--dry-run", action="store_true",
                        help="Don't write to DB — just probe API + embeddings")
    parser.add_argument("--limit", type=int, default=None,
                        help="Process only first N workers (debugging)")
    parser.add_argument("--no-incremental", action="store_true",
                        help="Force full re-sync (ignores already-enrolled workers)")
    args = parser.parse_args()

    stats = sync(
        args.endpoint, args.token,
        dry_run=args.dry_run,
        limit=args.limit,
        incremental=not args.no_incremental,
    )

    print("\n" + "═" * 60)
    print("  sync_users result")
    print("═" * 60)
    for k, v in stats.items():
        print(f"  {k:24s} : {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# Silence the unused-import that ruff may flag — io is imported in case the
# script grows to handle multipart uploads later.
_ = io
