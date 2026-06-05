"""Enroll workers from `test_data/workers/<Name>/*.jpg` into the Attendance DB.

Per-photo storage (per user preference + recognition benchmark): each
reference photo becomes its OWN row in `user_embeddings`. Averaging across
photos was rejected — it loses identity variance (frontal vs. profile vs.
glasses-on).

Schema flow:
  1. INSERT one row into `users` per worker (full_name + role)
  2. For each photo: detect+align+embed via FacePipeline, then INSERT
     into `user_embeddings(user_id, embedding, source_filename, ...)`

ANN search at query time then joins user_embeddings → users and takes the
best (max) per-photo similarity per user_id.

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/enroll_workers.py
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/enroll_workers.py --truncate
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "worker-ai"))
sys.path.insert(0, str(ROOT))

from pipeline import FacePipeline  # noqa: E402


WORKERS_DIR = ROOT / "test_data" / "workers"
IMAGE_EXTS = {".jpg", ".jpeg", ".png"}


def _conninfo() -> str:
    return (
        f"host={os.getenv('DB_HOST', 'localhost')} "
        f"port={os.getenv('DB_PORT', '5434')} "
        f"dbname={os.getenv('DB_NAME', 'attendance')} "
        f"user={os.getenv('DB_USER', 'attendance_dev')} "
        f"password={os.getenv('DB_PASSWORD', 'devpass')}"
    )


def _to_pgvector_literal(arr: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in arr) + "]"


def enroll_worker(
    conn: psycopg.Connection,
    pipeline: FacePipeline,
    worker_dir: Path,
    *,
    role: str,
    detection_model: str,
    recognition_model: str,
) -> dict:
    """INSERT one user + N embeddings (one per photo).

    Photos with no detected face are skipped (logged).
    Returns: {"user_id", "name", "embeddings_stored", "skipped"}
    """
    photos = sorted(p for p in worker_dir.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    if not photos:
        return {"user_id": None, "name": worker_dir.name, "embeddings_stored": 0, "skipped": 0}

    # 1) Insert user (full_name + role only — no canonical embedding)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (full_name, role, is_active) VALUES (%s, %s, true) RETURNING id",
            (worker_dir.name, role),
        )
        row = cur.fetchone()
        user_id = int(row[0]) if row else None

    if user_id is None:
        return {"user_id": None, "name": worker_dir.name, "embeddings_stored": 0, "skipped": len(photos)}

    # 2) For each photo, INSERT per-photo embedding
    stored = 0
    skipped = 0
    for photo in photos:
        img = cv2.imread(str(photo))
        if img is None:
            skipped += 1
            continue
        faces = pipeline.analyze(img)
        if not faces:
            skipped += 1
            continue
        best = max(faces, key=lambda f: f.detection_score)
        if best.embedding is None:
            skipped += 1
            continue

        vec_str = _to_pgvector_literal(best.embedding)
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_embeddings
                    (user_id, embedding, source_path, source_filename,
                     detection_score, detection_model, recognition_model)
                VALUES (%s, %s::vector, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    vec_str,
                    str(photo),
                    photo.name,
                    best.detection_score,
                    detection_model,
                    recognition_model,
                ),
            )
        stored += 1

    conn.commit()
    return {
        "user_id": user_id,
        "name": worker_dir.name,
        "embeddings_stored": stored,
        "skipped": skipped,
    }


def enroll(
    pipeline: FacePipeline,
    workers_dir: Path,
    *,
    role: str = "employee",
    truncate: bool = False,
) -> dict:
    """Walk worker folders; INSERT one user + N embeddings per worker."""
    det = os.getenv("DETECTION_MODEL", "yolov11n-face")
    rec = os.getenv("RECOGNITION_MODEL", "arcface_r50")

    stats = {"workers": 0, "embeddings": 0, "skipped": 0}
    with psycopg.connect(_conninfo()) as conn:
        if truncate:
            with conn.cursor() as cur:
                cur.execute("TRUNCATE TABLE user_embeddings, users RESTART IDENTITY CASCADE")
                conn.commit()
                print("✓ Tables truncated (users, user_embeddings)\n")

        for worker_dir in sorted(p for p in workers_dir.iterdir() if p.is_dir()):
            result = enroll_worker(
                conn, pipeline, worker_dir,
                role=role, detection_model=det, recognition_model=rec,
            )
            if result["embeddings_stored"] > 0:
                stats["workers"] += 1
                stats["embeddings"] += result["embeddings_stored"]
                print(
                    f"  ✓ id={result['user_id']:3d}  {result['name']:20s}  "
                    f"{result['embeddings_stored']} embedding(s)"
                    + (f"  [{result['skipped']} skipped]" if result["skipped"] else "")
                )
            else:
                stats["skipped"] += 1
                print(f"  ⚠ {result['name']}: no faces detected (skipping)")

    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Per-photo worker enrollment into pgvector")
    parser.add_argument("--workers-dir", type=Path, default=WORKERS_DIR)
    parser.add_argument(
        "--truncate", action="store_true",
        help="TRUNCATE users + user_embeddings before enrolling (fresh start)",
    )
    parser.add_argument("--role", default="employee")
    args = parser.parse_args()

    if not args.workers_dir.exists():
        sys.exit(f"workers dir not found: {args.workers_dir}")

    det = os.getenv("DETECTION_MODEL", "yolov11n-face")
    rec = os.getenv("RECOGNITION_MODEL", "arcface_r50")
    print(f"FacePipeline: det={det}, rec={rec}")
    pipeline = FacePipeline()
    pipeline.warmup()
    print("Pipeline ready.\n")

    print(f"Enrolling from {args.workers_dir}\n")
    stats = enroll(pipeline, args.workers_dir, role=args.role, truncate=args.truncate)

    print("\n" + "═" * 60)
    print(f"  Workers enrolled : {stats['workers']}")
    print(f"  Total embeddings : {stats['embeddings']}")
    print(f"  Workers skipped  : {stats['skipped']}")
    print("═" * 60)

    # DB sanity
    with psycopg.connect(_conninfo()) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM users WHERE is_active = true")
        n_users = cur.fetchone()[0]  # type: ignore[index]
        cur.execute("SELECT count(*) FROM user_embeddings")
        n_emb = cur.fetchone()[0]  # type: ignore[index]
        cur.execute(
            "SELECT u.full_name, count(e.id) FROM users u "
            "LEFT JOIN user_embeddings e ON e.user_id = u.id "
            "GROUP BY u.full_name ORDER BY count(e.id) DESC LIMIT 5"
        )
        print(f"\nDB state: {n_users} users, {n_emb} embeddings")
        print("Top by embedding count:")
        for name, c in cur.fetchall():
            print(f"  {name:20s} {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
