"""Recognition benchmark: for each query image, find Top-10 most similar workers.

Pipeline:
1. ENROLLMENT (workers database):
   - Read all photos in test_data/workers/<Name>/
   - Detect face, extract ArcFace embedding
   - Average embeddings per worker (more stable identity vector)

2. QUERY (test_data/r2/<Name>/):
   - Read all query photos
   - Detect face, extract embedding
   - Cosine similarity vs all worker embeddings
   - Top-10 ranking by similarity

3. DEBUG OUTPUT:
   - Annotated image with bbox + Top-10 worker thumbnails on the side
   - JSON with rankings + scores
   - Markdown report

Models tested (selectable):
  --recognition arcface_r50    (buffalo_l, baseline)
  --recognition arcface_r100   (antelopev2, stronger, default)

Output:
  test_data/recognition_results/<query_person>/<recognition_model>/
    ├── <query_image>_top10.jpg     ← visualization
    └── <query_image>_top10.json    ← ranking details

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognition_top10.py
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from insightface.app import FaceAnalysis  # type: ignore[import-untyped]


ROOT = Path(__file__).resolve().parent.parent
WORKERS_DIR = ROOT / "test_data" / "workers"
R2_DIR = ROOT / "test_data" / "r2"
OUT_DIR = ROOT / "test_data" / "recognition_results"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"}
TOP_K = 10
THUMBNAIL_SIZE = 100  # px


# ─── Models ───

RECOGNITION_MODELS = {
    "arcface_r50": "buffalo_l",        # ArcFace ResNet-50, 167MB
    "arcface_r100": "antelopev2",       # ArcFace ResNet-100, 261MB (default)
}


@dataclass
class WorkerEntry:
    """Enrolled worker with averaged embedding."""

    name: str
    photos: list[Path]
    embedding: np.ndarray  # (512,)
    representative_photo: Path  # for thumbnails


@dataclass
class MatchRanking:
    """Single match in top-K ranking."""

    worker_name: str
    similarity: float  # cosine [-1, 1]
    representative_photo: Path


# ─── Pipeline ───


def init_pipeline(model_bundle: str) -> FaceAnalysis:
    """Initialize InsightFace pipeline with chosen recognition bundle."""
    app = FaceAnalysis(
        name=model_bundle,
        providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
    )
    app.prepare(ctx_id=0, det_size=(640, 640))
    return app


def extract_embedding(
    app: FaceAnalysis, img: np.ndarray
) -> tuple[np.ndarray | None, Any | None]:
    """Detect biggest face and return its 512-dim embedding."""
    faces = app.get(img)
    if not faces:
        return None, None

    # Pick highest detection score (or biggest bbox)
    best = max(faces, key=lambda f: float(f.det_score))
    if not hasattr(best, "normed_embedding") or best.normed_embedding is None:
        return None, best
    return best.normed_embedding.astype(np.float32), best


def enroll_workers(
    app: FaceAnalysis, workers_dir: Path
) -> dict[str, WorkerEntry]:
    """Build database: worker name → averaged embedding."""
    print(f"\n▶ Enrolling workers from {workers_dir}")

    db: dict[str, WorkerEntry] = {}
    for person_dir in sorted(workers_dir.iterdir()):
        if not person_dir.is_dir():
            continue

        photos = sorted(p for p in person_dir.iterdir() if p.suffix in IMAGE_EXTS)
        if not photos:
            continue

        embeddings: list[np.ndarray] = []
        used_photos: list[Path] = []
        for photo_path in photos:
            img = cv2.imread(str(photo_path))
            if img is None:
                continue
            emb, _ = extract_embedding(app, img)
            if emb is not None:
                embeddings.append(emb)
                used_photos.append(photo_path)

        if not embeddings:
            print(f"  ⚠ {person_dir.name}: no usable photos (no face detected)")
            continue

        # Average + re-normalize (centroid = identity vector)
        avg = np.mean(embeddings, axis=0)
        avg = avg / max(np.linalg.norm(avg), 1e-9)

        db[person_dir.name] = WorkerEntry(
            name=person_dir.name,
            photos=used_photos,
            embedding=avg.astype(np.float32),
            representative_photo=used_photos[0],
        )
        print(f"  ✓ {person_dir.name:20s}  {len(embeddings)}/{len(photos)} photos enrolled")

    print(f"\n✓ Total enrolled: {len(db)} workers\n")
    return db


def rank_top_k(
    query_emb: np.ndarray, db: dict[str, WorkerEntry], k: int = TOP_K
) -> list[MatchRanking]:
    """Cosine similarity vs all workers; return Top-K."""
    scores: list[tuple[float, WorkerEntry]] = []
    for entry in db.values():
        sim = float(np.dot(query_emb, entry.embedding))
        scores.append((sim, entry))

    scores.sort(key=lambda s: s[0], reverse=True)
    return [
        MatchRanking(
            worker_name=entry.name,
            similarity=sim,
            representative_photo=entry.representative_photo,
        )
        for sim, entry in scores[:k]
    ]


def annotate_query(
    img: np.ndarray,
    face_bbox: tuple[int, int, int, int] | None,
    top_k: list[MatchRanking],
    query_filename: str,
    model_name: str,
) -> np.ndarray:
    """Compose: original image + bbox + sidebar with top-K thumbnails."""
    h, w = img.shape[:2]

    # Sidebar dimensions
    sidebar_w = THUMBNAIL_SIZE + 200  # thumbnail + text
    canvas_w = w + sidebar_w
    canvas_h = max(h, TOP_K * (THUMBNAIL_SIZE + 4) + 60)
    canvas = np.full((canvas_h, canvas_w, 3), 30, dtype=np.uint8)

    # Place original image
    canvas[:h, :w] = img

    # Header
    cv2.rectangle(canvas, (0, 0), (w, 30), (50, 50, 50), -1)
    cv2.putText(
        canvas,
        f"{model_name}  |  {query_filename[:50]}",
        (5, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (0, 255, 255),
        1,
    )

    # Draw face bbox
    if face_bbox is not None:
        x1, y1, x2, y2 = face_bbox
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 255, 0), 3)

    # Sidebar header
    cv2.putText(
        canvas, "TOP 10 MATCHES",
        (w + 8, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 255, 255),
        2,
    )

    # Top-K thumbnails
    for rank, match in enumerate(top_k):
        y_offset = 40 + rank * (THUMBNAIL_SIZE + 8)

        # Load thumbnail
        thumb_img = cv2.imread(str(match.representative_photo))
        if thumb_img is None:
            thumb = np.zeros((THUMBNAIL_SIZE, THUMBNAIL_SIZE, 3), dtype=np.uint8)
        else:
            # Resize keeping aspect
            th, tw = thumb_img.shape[:2]
            scale = THUMBNAIL_SIZE / max(th, tw)
            new_w = int(tw * scale)
            new_h = int(th * scale)
            thumb_resized = cv2.resize(thumb_img, (new_w, new_h))
            thumb = np.zeros((THUMBNAIL_SIZE, THUMBNAIL_SIZE, 3), dtype=np.uint8)
            dy = (THUMBNAIL_SIZE - new_h) // 2
            dx = (THUMBNAIL_SIZE - new_w) // 2
            thumb[dy : dy + new_h, dx : dx + new_w] = thumb_resized

        # Place thumbnail
        x_thumb = w + 5
        if y_offset + THUMBNAIL_SIZE > canvas_h:
            break
        canvas[y_offset : y_offset + THUMBNAIL_SIZE, x_thumb : x_thumb + THUMBNAIL_SIZE] = thumb

        # Border by score
        sim = match.similarity
        if sim >= 0.55:
            color = (0, 220, 0)        # strong match
        elif sim >= 0.40:
            color = (0, 220, 220)      # possible match
        else:
            color = (50, 50, 220)      # unlikely
        cv2.rectangle(
            canvas,
            (x_thumb, y_offset),
            (x_thumb + THUMBNAIL_SIZE, y_offset + THUMBNAIL_SIZE),
            color, 2,
        )

        # Rank + name + score
        text_x = x_thumb + THUMBNAIL_SIZE + 6
        cv2.putText(
            canvas, f"#{rank + 1} {match.worker_name[:14]}",
            (text_x, y_offset + 25),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1,
        )
        cv2.putText(
            canvas, f"sim: {sim:.4f}",
            (text_x, y_offset + 50),
            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1,
        )

    return canvas


def process_query_set(
    app: FaceAnalysis,
    db: dict[str, WorkerEntry],
    query_dir: Path,
    out_dir: Path,
    model_name: str,
) -> dict[str, Any]:
    """Process all query images in one directory; save debug + JSON."""
    query_person = query_dir.name
    out_subdir = out_dir / query_person / model_name
    out_subdir.mkdir(parents=True, exist_ok=True)

    images = sorted(p for p in query_dir.iterdir() if p.suffix in IMAGE_EXTS)
    print(f"\n▶ Query: {query_person} ({len(images)} images)")

    rankings: list[dict[str, Any]] = []
    no_face = 0
    rank1_match_self = 0
    top10_match_self = 0

    for idx, img_path in enumerate(images):
        img = cv2.imread(str(img_path))
        if img is None:
            continue

        t0 = time.monotonic()
        emb, face = extract_embedding(app, img)
        if emb is None:
            no_face += 1
            rankings.append({
                "file": img_path.name,
                "no_face": True,
                "top10": [],
                "latency_ms": (time.monotonic() - t0) * 1000,
            })
            continue

        top10 = rank_top_k(emb, db, k=TOP_K)
        dt_ms = (time.monotonic() - t0) * 1000

        # Self-match check (does the query person appear in top results?)
        top_names = [m.worker_name for m in top10]
        if top10 and top10[0].worker_name == query_person:
            rank1_match_self += 1
        if query_person in top_names:
            top10_match_self += 1

        # Save annotated debug image
        face_bbox = None
        if face is not None and hasattr(face, "bbox"):
            face_bbox = tuple(int(v) for v in face.bbox)  # type: ignore[assignment]

        annotated = annotate_query(img, face_bbox, top10, img_path.name, model_name)
        debug_path = out_subdir / f"{img_path.stem}_top10.jpg"
        cv2.imwrite(str(debug_path), annotated)

        rankings.append({
            "file": img_path.name,
            "top10": [
                {"rank": i + 1, "name": m.worker_name, "similarity": round(m.similarity, 4)}
                for i, m in enumerate(top10)
            ],
            "latency_ms": round(dt_ms, 2),
        })

        if (idx + 1) % 25 == 0:
            print(f"  {idx + 1}/{len(images)} processed")

    # Save JSON summary
    summary = {
        "model": model_name,
        "query_person": query_person,
        "total_images": len(images),
        "no_face_detected": no_face,
        "with_face": len(images) - no_face,
        "rank1_match_query_person": rank1_match_self,
        "top10_match_query_person": top10_match_self,
        "rank1_accuracy": round(rank1_match_self / max(1, len(images) - no_face), 4),
        "top10_recall": round(top10_match_self / max(1, len(images) - no_face), 4),
        "rankings": rankings,
    }
    (out_subdir / "_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False)
    )

    print(f"  ✓ {query_person}: rank-1={summary['rank1_accuracy']:.2%}, "
          f"top10-recall={summary['top10_recall']:.2%}, no_face={no_face}")

    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--recognition",
        default="arcface_r100",
        choices=list(RECOGNITION_MODELS),
        help="Recognition model (default: arcface_r100 = antelopev2)",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Single query person folder (default: all in r2/)",
    )
    args = parser.parse_args()

    model_bundle = RECOGNITION_MODELS[args.recognition]
    print("═" * 70)
    print(f"  Recognition Benchmark: {args.recognition} ({model_bundle})")
    print("═" * 70)

    app = init_pipeline(model_bundle)
    db = enroll_workers(app, WORKERS_DIR)

    if not db:
        print("✗ No workers enrolled (empty database)")
        return 1

    # Determine query directories
    if args.query:
        query_dirs = [R2_DIR / args.query]
        if not query_dirs[0].is_dir():
            print(f"✗ {query_dirs[0]} not found")
            return 1
    else:
        query_dirs = sorted(p for p in R2_DIR.iterdir() if p.is_dir())

    # Process each
    all_summaries = []
    for qd in query_dirs:
        summary = process_query_set(app, db, qd, OUT_DIR, args.recognition)
        all_summaries.append(summary)

    # Overall summary
    print("\n" + "═" * 70)
    print("  OVERALL RECOGNITION SUMMARY")
    print("═" * 70)
    print(f"\n{'Query':<20} {'Images':<10} {'No-face':<10} "
          f"{'Rank-1':<12} {'Top-10':<12}")
    print("─" * 70)
    for s in all_summaries:
        print(
            f"{s['query_person']:<20} "
            f"{s['total_images']:<10} "
            f"{s['no_face_detected']:<10} "
            f"{s['rank1_accuracy']:<12.2%} "
            f"{s['top10_recall']:<12.2%}"
        )

    # Global JSON
    (OUT_DIR / f"_overall_{args.recognition}.json").write_text(
        json.dumps({
            "model": args.recognition,
            "model_bundle": model_bundle,
            "enrolled_workers": list(db),
            "summaries": all_summaries,
        }, indent=2, ensure_ascii=False)
    )

    print(f"\n✓ Debug images: {OUT_DIR}/<query>/<model>/<image>_top10.jpg")
    print(f"✓ Per-query JSON: {OUT_DIR}/<query>/<model>/_summary.json")
    print(f"✓ Overall:        {OUT_DIR}/_overall_{args.recognition}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
