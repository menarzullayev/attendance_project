#!/usr/bin/env python3
"""Fresh DB + enroll Mansurbek from test_data image (no Yii2 batch).

Usage:
  python scripts/bootstrap_mansurbek_image_test.py           # enroll
  python scripts/bootstrap_mansurbek_image_test.py --verify-only  # FAISS match only
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "apps" / "backend"
IMAGE = ROOT / "test_data" / "workers" / "Mansurbek" / "Mansurbek.jpg"

os.environ.setdefault("ATTENDANCE_HOME", str(ROOT))
os.environ["DB_PATH"] = str(ROOT / "data" / "attendance.db")
if (ROOT / "models" / "detection").is_dir():
    os.environ.setdefault("MODELS_DETECTION_DIR", str(ROOT / "models" / "detection"))
if (ROOT / "models" / "insightface").is_dir():
    os.environ.setdefault("MODELS_INSIGHTFACE_DIR", str(ROOT / "models" / "insightface"))

sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

import cv2  # noqa: E402
from infrastructure.ai_db import search_face, upsert_user, upsert_user_embedding  # noqa: E402
from infrastructure.migrate import run_migrations  # noqa: E402
from pipeline.face_pipeline import FacePipeline  # noqa: E402


def _analyze_image() -> tuple[object, list]:
    if not IMAGE.is_file():
        raise SystemExit(f"Image not found: {IMAGE}")
    img = cv2.imread(str(IMAGE))
    if img is None:
        raise SystemExit(f"Cannot read image: {IMAGE}")
    pipeline = FacePipeline()
    pipeline.warmup()
    detections = pipeline.analyze(img)
    if not detections:
        raise SystemExit("No face detected in Mansurbek.jpg")
    best = max(detections, key=lambda d: d.detection_score)
    if best.embedding is None:
        raise SystemExit("Embedding generation failed")
    return best, detections


def enroll() -> None:
    run_migrations()
    upsert_user({
        "id": 1,
        "sammu_user_id": 1,
        "full_name": "Narzullayev Mansurbek",
        "role": "teacher",
        "group_id": None,
        "department_id": None,
        "faculty_id": None,
        "photo_url": str(IMAGE),
        "email": None,
        "phone": None,
        "is_active": True,
    })
    best, _ = _analyze_image()
    upsert_user_embedding(1, best.embedding.tobytes())
    print(
        f"OK: user_id=1 enrolled, detection_score={best.detection_score:.3f}, "
        f"embedding_dim={best.embedding.shape[0]}"
    )


def verify_only() -> None:
    best, detections = _analyze_image()
    print(f"faces_detected={len(detections)}")
    matches = search_face(best.embedding.tobytes(), threshold=0.45, top_k=1)
    if not matches:
        raise SystemExit("FAIL: no FAISS match")
    m = matches[0]
    print(
        f"OK: matched user_id={m['user_id']} name={m['full_name']} "
        f"similarity={m['similarity']:.3f} det_score={best.detection_score:.3f}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Mansurbek image enroll/verify")
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Skip enroll; verify FAISS match against existing DB",
    )
    args = parser.parse_args()
    if args.verify_only:
        verify_only()
    else:
        enroll()


if __name__ == "__main__":
    main()
