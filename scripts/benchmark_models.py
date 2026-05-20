"""Benchmark multiple InsightFace detection models on real worker photos.

Compares detection rate, confidence, and latency across:
- buffalo_s (SCRFD-500MF, ~16 MB)
- buffalo_m (SCRFD-2.5G, ~313 MB)
- buffalo_l (SCRFD-10GF, ~328 MB) ← current production
- antelopev2 (SCRFD-10G + ArcFace R100, ~362 MB) ← newest

Output: test_data/benchmark/<model>/<person>/<image>_detected.<ext>
        test_data/benchmark/_report.md
        test_data/benchmark/_results.json

Run: bash scripts/run_with_gpu.sh .venv/bin/python scripts/benchmark_models.py
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from insightface.app import FaceAnalysis  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parent.parent
WORKERS_DIR = ROOT / "test_data" / "workers"
BENCH_DIR = ROOT / "test_data" / "benchmark"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"}

# Bundles to test (in increasing capability order)
BUNDLES = [
    ("buffalo_s", "SCRFD-500MF — smallest, fastest"),
    ("buffalo_m", "SCRFD-2.5G — medium"),
    ("buffalo_l", "SCRFD-10GF — current production (default)"),
    ("antelopev2", "SCRFD-10GF + ArcFace-R100 — newest, strongest recognition"),
]


def collect_images() -> list[tuple[str, Path]]:
    items = []
    for person_dir in sorted(WORKERS_DIR.iterdir()):
        if not person_dir.is_dir():
            continue
        for img_path in sorted(person_dir.iterdir()):
            if img_path.suffix in IMAGE_EXTS:
                items.append((person_dir.name, img_path))
    return items


def annotate(img: np.ndarray, faces: list, model_name: str) -> np.ndarray:  # type: ignore[type-arg]
    out = img.copy()
    h, w = out.shape[:2]

    # Header with model name
    header_h = 40
    cv2.rectangle(out, (0, 0), (w, header_h), (30, 30, 30), -1)
    cv2.putText(
        out, model_name, (10, 28),
        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2,
    )

    for face in faces:
        x1, y1, x2, y2 = (int(v) for v in face.bbox)
        score = float(face.det_score)
        color = (0, 255, 0) if score > 0.85 else (0, 255, 255) if score > 0.6 else (0, 0, 255)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 3)
        label = f"{score:.2%}"
        (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(out, (x1, y1 - lh - 8), (x1 + lw + 6, y1), color, -1)
        cv2.putText(out, label, (x1 + 3, y1 - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
        if hasattr(face, "kps") and face.kps is not None:
            for kp in face.kps:
                cv2.circle(out, (int(kp[0]), int(kp[1])), 3, color, -1)
    return out


def benchmark_bundle(
    bundle_name: str,
    description: str,
    images: list[tuple[str, Path]],
) -> dict[str, Any]:
    print(f"\n{'═' * 65}")
    print(f"  Testing: {bundle_name}  ({description})")
    print(f"{'═' * 65}")

    print(f"▶ Loading {bundle_name}...")
    t_load_start = time.monotonic()
    try:
        app = FaceAnalysis(
            name=bundle_name,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        app.prepare(ctx_id=0, det_size=(640, 640))
        t_load = time.monotonic() - t_load_start
        active = app.det_model.session.get_providers()[0]
        print(f"  ✓ Loaded in {t_load:.1f}s. Provider: {active}")
    except Exception as e:
        print(f"  ✗ Failed to load: {e}")
        return {
            "bundle": bundle_name,
            "description": description,
            "loaded": False,
            "error": str(e),
        }

    # Warm-up (first inference is always slower due to GPU kernel tuning)
    if images:
        warmup_img = cv2.imread(str(images[0][1]))
        if warmup_img is not None:
            app.get(warmup_img)

    bundle_dir = BENCH_DIR / bundle_name
    bundle_dir.mkdir(parents=True, exist_ok=True)

    latencies: list[float] = []
    confidences: list[float] = []
    per_image: list[dict[str, Any]] = []
    detected = 0
    missed = 0

    for person, src_path in images:
        img = cv2.imread(str(src_path))
        if img is None:
            continue
        t0 = time.monotonic()
        faces = app.get(img)
        dt_ms = (time.monotonic() - t0) * 1000
        latencies.append(dt_ms)

        if faces:
            detected += 1
            top = max(faces, key=lambda f: float(f.det_score))
            confidences.append(float(top.det_score))
        else:
            missed += 1

        # Save annotated
        annotated = annotate(img, faces, bundle_name)
        out_dir = bundle_dir / person
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{src_path.stem}_detected{src_path.suffix.lower()}"
        cv2.imwrite(str(out_path), annotated)

        per_image.append({
            "person": person,
            "file": src_path.name,
            "faces_detected": len(faces),
            "top_confidence": round(confidences[-1], 4) if faces else None,
            "latency_ms": round(dt_ms, 2),
        })

    # Statistics (skip first latency = warm-up, but already pre-warmed)
    return {
        "bundle": bundle_name,
        "description": description,
        "loaded": True,
        "model_load_seconds": round(t_load, 2),
        "total_images": len(images),
        "detected": detected,
        "missed": missed,
        "detection_rate": round(detected / len(images), 4) if images else 0,
        "latency_ms": {
            "min": round(min(latencies), 2),
            "max": round(max(latencies), 2),
            "avg": round(statistics.mean(latencies), 2),
            "median": round(statistics.median(latencies), 2),
            "p95": round(sorted(latencies)[int(len(latencies) * 0.95)], 2) if len(latencies) > 1 else 0,
        },
        "confidence": {
            "min": round(min(confidences), 4) if confidences else 0,
            "max": round(max(confidences), 4) if confidences else 0,
            "avg": round(statistics.mean(confidences), 4) if confidences else 0,
            "median": round(statistics.median(confidences), 4) if confidences else 0,
        },
        "per_image": per_image,
    }


def write_report(results: list[dict]) -> None:
    BENCH_DIR.mkdir(parents=True, exist_ok=True)

    # JSON
    (BENCH_DIR / "_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )

    # Markdown report
    md = ["# Detection Model Benchmark Report\n"]
    md.append(f"**Total images tested:** {results[0]['total_images'] if results else 0}")
    md.append(f"**GPU:** RTX 2080 Ti  ·  **Provider:** CUDAExecutionProvider\n")

    md.append("## Summary Table\n")
    md.append("| Bundle | Load (s) | Detect rate | Avg latency | p95 latency | Avg conf | Max conf |")
    md.append("|--------|----------|-------------|-------------|-------------|----------|----------|")
    for r in results:
        if not r["loaded"]:
            md.append(f"| **{r['bundle']}** | ✗ FAILED | — | — | — | — | — |")
            continue
        md.append(
            f"| **{r['bundle']}** "
            f"| {r['model_load_seconds']:.1f} "
            f"| {r['detected']}/{r['total_images']} ({r['detection_rate']:.1%}) "
            f"| {r['latency_ms']['avg']:.1f} ms "
            f"| {r['latency_ms']['p95']:.1f} ms "
            f"| {r['confidence']['avg']:.3f} "
            f"| {r['confidence']['max']:.3f} |"
        )

    md.append("\n## Bundle descriptions\n")
    for r in results:
        md.append(f"- **{r['bundle']}** — {r['description']}")

    md.append("\n## Output files\n")
    for r in results:
        if r["loaded"]:
            md.append(f"- `test_data/benchmark/{r['bundle']}/<person>/<image>_detected.*`")
    md.append("- `test_data/benchmark/_results.json` — full per-image data\n")

    md.append("## Recommendation\n")
    if results:
        best = max(
            (r for r in results if r["loaded"]),
            key=lambda r: (r["detection_rate"], r["confidence"]["avg"], -r["latency_ms"]["avg"]),
        )
        md.append(f"**Best balance:** `{best['bundle']}` — "
                  f"{best['detection_rate']:.1%} detection, "
                  f"{best['confidence']['avg']:.3f} avg confidence, "
                  f"{best['latency_ms']['avg']:.1f} ms avg latency.\n")

    (BENCH_DIR / "_report.md").write_text("\n".join(md))


def main() -> int:
    print("═" * 65)
    print("  InsightFace Detection Model Benchmark")
    print("═" * 65)

    images = collect_images()
    if not images:
        print(f"✗ No images in {WORKERS_DIR}")
        return 1

    print(f"\n▶ Found {len(images)} test images across "
          f"{len(set(p for p, _ in images))} persons\n")

    results = []
    for bundle, desc in BUNDLES:
        results.append(benchmark_bundle(bundle, desc, images))

    # Summary
    print("\n" + "═" * 65)
    print("  BENCHMARK SUMMARY")
    print("═" * 65)
    print(f"\n{'Bundle':<14} {'Detect':<14} {'Avg ms':<10} {'p95 ms':<10} {'Avg conf':<10}")
    print("─" * 65)
    for r in results:
        if not r["loaded"]:
            print(f"{r['bundle']:<14} ✗ FAILED")
            continue
        rate = f"{r['detected']}/{r['total_images']}"
        print(
            f"{r['bundle']:<14} "
            f"{rate:<14} "
            f"{r['latency_ms']['avg']:<10.1f} "
            f"{r['latency_ms']['p95']:<10.1f} "
            f"{r['confidence']['avg']:<10.3f}"
        )

    write_report(results)

    print(f"\n✓ Report: test_data/benchmark/_report.md")
    print(f"✓ JSON:   test_data/benchmark/_results.json")
    print(f"✓ Annotated images: test_data/benchmark/<bundle>/<person>/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
