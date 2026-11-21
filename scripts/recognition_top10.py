"""Recognition benchmark: per-photo embedding storage + per-photo comparison.

KEY DESIGN (updated per user request):
- Each enrolled worker keeps ALL their photo embeddings SEPARATELY
  (no averaging — preserves identity variance)
- Query embedding is compared with EACH stored photo individually
- For each worker: similarity_per_photo = [sim_photo1, sim_photo2, ...]
- Worker ranking by MAX similarity (best matching shot)
- Visualization shows similarity to EACH reference photo of top workers

This way, user sees: "this query face matches Saidakbar's photo 1 at 0.40,
photo 2 at 0.32, photo 3 at 0.45" — which is more informative than a
single averaged number.

Output:
  test_data/recognition_results/<query_person>/<recognition_model>/
    ├── <query_image>_top10.jpg     ← visualization (top-10 + per-photo)
    └── <query_image>_top10.json    ← detailed rankings + per-photo scores
    └── _summary.json               ← per-query stats

Run:
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognition_top10.py
  bash scripts/run_with_gpu.sh .venv/bin/python scripts/recognition_top10.py --recognition arcface_r50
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
THUMBNAIL_SIZE = 90


RECOGNITION_MODELS = {
    "arcface_mbf": "buffalo_s",      # MobileFaceNet, ~13MB (fastest)
    "arcface_r50": "buffalo_l",      # ArcFace ResNet-50, ~166MB
    "arcface_r100": "antelopev2",    # ArcFace ResNet-100, ~250MB (most accurate)
}


# ─── Data structures ───


@dataclass(frozen=True)
class WorkerPhoto:
    """A single enrolled photo with its embedding."""

    worker_name: str
    photo_path: Path
    embedding: np.ndarray  # (512,), L2-normalized


@dataclass(frozen=True)
class PerPhotoMatch:
    """Similarity to a single reference photo."""

    photo_path: Path
    similarity: float


@dataclass(frozen=True)
class WorkerMatch:
    """Aggregated match across all of a worker's photos."""

    worker_name: str
    photos: list[PerPhotoMatch]  # one per stored photo
    best_similarity: float       # max across all photos
    best_photo: Path             # which photo gave the best score
    mean_similarity: float       # average across all photos


# ─── Pipeline ───


def init_pipeline(model_bundle: str) -> FaceAnalysis:
    app = FaceAnalysis(
        name=model_bundle,
        providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
    )
    app.prepare(ctx_id=0, det_size=(640, 640))
    return app


def extract_embedding(
    app: FaceAnalysis, img: np.ndarray
) -> tuple[np.ndarray | None, Any | None]:
    """Detect best face; return (512-dim normed embedding, face object)."""
    faces = app.get(img)
    if not faces:
        return None, None
    best = max(faces, key=lambda f: float(f.det_score))
    if not hasattr(best, "normed_embedding") or best.normed_embedding is None:
        return None, best
    return best.normed_embedding.astype(np.float32), best


def enroll_workers(app: FaceAnalysis, workers_dir: Path) -> list[WorkerPhoto]:
    """Build flat list of (worker, photo, embedding). No averaging."""
    print(f"\n▶ Enrolling workers from {workers_dir}")

    enrolled: list[WorkerPhoto] = []
    skipped: list[Path] = []

    for person_dir in sorted(workers_dir.iterdir()):
        if not person_dir.is_dir():
            continue
        photos = sorted(p for p in person_dir.iterdir() if p.suffix in IMAGE_EXTS)
        person_count = 0
        for photo_path in photos:
            img = cv2.imread(str(photo_path))
            if img is None:
                skipped.append(photo_path)
                continue
            emb, _ = extract_embedding(app, img)
            if emb is None:
                skipped.append(photo_path)
                continue
            enrolled.append(WorkerPhoto(
                worker_name=person_dir.name,
                photo_path=photo_path,
                embedding=emb,
            ))
            person_count += 1
        if person_count > 0:
            print(f"  ✓ {person_dir.name:20s}  {person_count} photo(s) stored separately")
        else:
            print(f"  ⚠ {person_dir.name}: no face detected in any photo")

    n_workers = len(set(p.worker_name for p in enrolled))
    print(f"\n✓ Enrolled: {n_workers} workers, {len(enrolled)} total photos")
    if skipped:
        print(f"  (skipped {len(skipped)} photos with no detected face)")
    return enrolled


def rank_workers_per_photo(
    query_emb: np.ndarray,
    enrolled: list[WorkerPhoto],
    k: int = TOP_K,
) -> list[WorkerMatch]:
    """For each worker, compute similarity to ALL their photos; rank by best.

    Returns top-K worker matches, each containing per-photo similarities.
    """
    # Group photos by worker, compute similarity to each
    by_worker: dict[str, list[PerPhotoMatch]] = {}
    for entry in enrolled:
        sim = float(np.dot(query_emb, entry.embedding))
        by_worker.setdefault(entry.worker_name, []).append(
            PerPhotoMatch(photo_path=entry.photo_path, similarity=sim)
        )

    matches: list[WorkerMatch] = []
    for worker_name, photo_matches in by_worker.items():
        photo_matches_sorted = sorted(
            photo_matches, key=lambda m: m.similarity, reverse=True
        )
        sims = [m.similarity for m in photo_matches_sorted]
        matches.append(WorkerMatch(
            worker_name=worker_name,
            photos=photo_matches_sorted,
            best_similarity=max(sims),
            best_photo=photo_matches_sorted[0].photo_path,
            mean_similarity=float(np.mean(sims)),
        ))

    matches.sort(key=lambda m: m.best_similarity, reverse=True)
    return matches[:k]


# ─── Visualization ───


def _load_thumbnail(path: Path, size: int = THUMBNAIL_SIZE) -> np.ndarray:
    """Load + resize to square thumbnail with padding."""
    img = cv2.imread(str(path))
    if img is None:
        return np.zeros((size, size, 3), dtype=np.uint8)
    h, w = img.shape[:2]
    scale = size / max(h, w)
    new_w, new_h = int(w * scale), int(h * scale)
    resized = cv2.resize(img, (new_w, new_h))
    canvas = np.zeros((size, size, 3), dtype=np.uint8)
    canvas[(size - new_h) // 2 : (size - new_h) // 2 + new_h,
           (size - new_w) // 2 : (size - new_w) // 2 + new_w] = resized
    return canvas


def annotate_query(
    img: np.ndarray,
    face_bbox: tuple[int, int, int, int] | None,
    top_matches: list[WorkerMatch],
    query_filename: str,
    model_name: str,
) -> np.ndarray:
    """Compose: query image + bbox + sidebar with Top-10 (each showing per-photo sims)."""
    h, w = img.shape[:2]

    # Per-worker row: thumbnail + name + best/mean + per-photo bars
    row_h = THUMBNAIL_SIZE + 8
    sidebar_w = THUMBNAIL_SIZE + 360
    canvas_w = w + sidebar_w
    canvas_h = max(h, TOP_K * row_h + 60)
    canvas = np.full((canvas_h, canvas_w, 3), 25, dtype=np.uint8)

    # Place query
    canvas[:h, :w] = img

    # Header
    cv2.rectangle(canvas, (0, 0), (w, 30), (50, 50, 50), -1)
    cv2.putText(
        canvas, f"{model_name}  |  {query_filename[:55]}",
        (5, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 1,
    )

    if face_bbox:
        x1, y1, x2, y2 = face_bbox
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 255, 0), 3)

    # Sidebar
    cv2.putText(
        canvas, "TOP 10 (per-photo sims)",
        (w + 8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2,
    )

    for rank, match in enumerate(top_matches):
        y_offset = 40 + rank * row_h
        if y_offset + THUMBNAIL_SIZE > canvas_h:
            break

        # Thumbnail (best matching photo of this worker)
        thumb = _load_thumbnail(match.best_photo)
        canvas[y_offset : y_offset + THUMBNAIL_SIZE,
               w + 5 : w + 5 + THUMBNAIL_SIZE] = thumb

        # Border color by best score
        best = match.best_similarity
        if best >= 0.55:
            color = (0, 220, 0)
        elif best >= 0.40:
            color = (0, 220, 220)
        elif best >= 0.25:
            color = (50, 150, 220)
        else:
            color = (50, 50, 200)
        cv2.rectangle(
            canvas,
            (w + 5, y_offset),
            (w + 5 + THUMBNAIL_SIZE, y_offset + THUMBNAIL_SIZE),
            color, 2,
        )

        # Text column
        text_x = w + THUMBNAIL_SIZE + 12
        cv2.putText(
            canvas, f"#{rank + 1} {match.worker_name[:14]}",
            (text_x, y_offset + 18),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1,
        )
        cv2.putText(
            canvas, f"best:{best:.4f}  mean:{match.mean_similarity:.4f}",
            (text_x, y_offset + 38),
            cv2.FONT_HERSHEY_SIMPLEX, 0.42, (210, 210, 210), 1,
        )

        # Per-photo mini-bars (one row per stored photo)
        bar_y = y_offset + 48
        bar_max_w = 220
        for pidx, pm in enumerate(match.photos[:5]):  # max 5 visible
            label_y = bar_y + pidx * 8
            if label_y + 6 > y_offset + THUMBNAIL_SIZE - 2:
                break
            # Mini bar
            bar_w_px = max(2, int(bar_max_w * max(0, pm.similarity)))
            bar_color = (
                (0, 220, 0) if pm.similarity >= 0.55
                else (0, 220, 220) if pm.similarity >= 0.40
                else (50, 150, 220) if pm.similarity >= 0.25
                else (90, 90, 200)
            )
            cv2.rectangle(
                canvas,
                (text_x, label_y),
                (text_x + bar_w_px, label_y + 6),
                bar_color, -1,
            )
            cv2.putText(
                canvas, f"{pm.similarity:.3f}  {pm.photo_path.name[:18]}",
                (text_x + bar_max_w + 5, label_y + 7),
                cv2.FONT_HERSHEY_SIMPLEX, 0.32, (180, 180, 180), 1,
            )

    return canvas


def process_query(
    app: FaceAnalysis,
    enrolled: list[WorkerPhoto],
    query_dir: Path,
    out_dir: Path,
    model_name: str,
) -> dict[str, Any]:
    """Process all queries in one folder."""
    query_person = query_dir.name
    out_subdir = out_dir / query_person / model_name
    out_subdir.mkdir(parents=True, exist_ok=True)

    images = sorted(p for p in query_dir.iterdir() if p.suffix in IMAGE_EXTS)
    print(f"\n▶ Query: {query_person} ({len(images)} images)")

    rankings: list[dict[str, Any]] = []
    no_face = 0
    rank1_self = 0
    top10_self = 0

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
                "latency_ms": (time.monotonic() - t0) * 1000,
            })
            continue

        top10 = rank_workers_per_photo(emb, enrolled, k=TOP_K)
        dt_ms = (time.monotonic() - t0) * 1000

        top_names = [m.worker_name for m in top10]
        if top10 and top10[0].worker_name == query_person:
            rank1_self += 1
        if query_person in top_names:
            top10_self += 1

        face_bbox: tuple[int, int, int, int] | None = None
        if face is not None and hasattr(face, "bbox"):
            bb = face.bbox
            face_bbox = (int(bb[0]), int(bb[1]), int(bb[2]), int(bb[3]))

        annotated = annotate_query(img, face_bbox, top10, img_path.name, model_name)
        cv2.imwrite(str(out_subdir / f"{img_path.stem}_top10.jpg"), annotated)

        # JSON for this query
        rankings.append({
            "file": img_path.name,
            "latency_ms": round(dt_ms, 2),
            "top10": [
                {
                    "rank": rank + 1,
                    "worker": m.worker_name,
                    "best_similarity": round(m.best_similarity, 4),
                    "mean_similarity": round(m.mean_similarity, 4),
                    "best_matching_photo": m.best_photo.name,
                    "per_photo": [
                        {"photo": p.photo_path.name, "sim": round(p.similarity, 4)}
                        for p in m.photos
                    ],
                }
                for rank, m in enumerate(top10)
            ],
        })

        if (idx + 1) % 25 == 0:
            print(f"  {idx + 1}/{len(images)} processed")

    summary = {
        "model": model_name,
        "query_person": query_person,
        "total_images": len(images),
        "no_face_detected": no_face,
        "with_face": len(images) - no_face,
        "rank1_match_query_person": rank1_self,
        "top10_match_query_person": top10_self,
        "rank1_accuracy": round(rank1_self / max(1, len(images) - no_face), 4),
        "top10_recall": round(top10_self / max(1, len(images) - no_face), 4),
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
        "--recognition", default="arcface_r100",
        choices=list(RECOGNITION_MODELS),
    )
    parser.add_argument("--query", default=None, help="Single query folder")
    args = parser.parse_args()

    model_bundle = RECOGNITION_MODELS[args.recognition]
    print("═" * 70)
    print(f"  Recognition (per-photo): {args.recognition} ({model_bundle})")
    print("═" * 70)

    app = init_pipeline(model_bundle)
    enrolled = enroll_workers(app, WORKERS_DIR)
    if not enrolled:
        return 1

    if args.query:
        query_dirs = [R2_DIR / args.query]
    else:
        query_dirs = sorted(p for p in R2_DIR.iterdir() if p.is_dir())

    all_summaries = []
    for qd in query_dirs:
        all_summaries.append(process_query(app, enrolled, qd, OUT_DIR, args.recognition))

    # Overall
    print("\n" + "═" * 70)
    print("  OVERALL")
    print("═" * 70)
    print(f"\n{'Query':<20} {'Images':<10} {'No-face':<10} "
          f"{'Rank-1':<12} {'Top-10':<12}")
    print("─" * 70)
    for s in all_summaries:
        print(
            f"{s['query_person']:<20} {s['total_images']:<10} "
            f"{s['no_face_detected']:<10} "
            f"{s['rank1_accuracy']:<12.2%} {s['top10_recall']:<12.2%}"
        )

    (OUT_DIR / f"_overall_{args.recognition}.json").write_text(
        json.dumps({
            "model": args.recognition,
            "model_bundle": model_bundle,
            "enrolled_photos": len(enrolled),
            "enrolled_workers": sorted(set(p.worker_name for p in enrolled)),
            "summaries": all_summaries,
        }, indent=2, ensure_ascii=False)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
