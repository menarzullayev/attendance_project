"""Extended benchmark — InsightFace bundles + YOLO face models.

Models compared:
- InsightFace: buffalo_s, buffalo_m, buffalo_l, antelopev2 (SCRFD family)
- YOLO: yolov11n-face (lightweight modern alternative)

Output: test_data/benchmark/<model>/<person>/<image>_detected.<ext>
        test_data/benchmark/_full_report.md
        test_data/benchmark/_full_results.json
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np
from insightface.app import FaceAnalysis  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrfd_detector import SCRFDDetector  # noqa: E402
from yolo_face_detector import YOLOFaceDetector  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent
WORKERS_DIR = ROOT / "test_data" / "workers"
BENCH_DIR = ROOT / "test_data" / "benchmark"
MODELS_CACHE = Path.home() / ".cache" / "sas_models"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"}


class Detector(Protocol):
    """Unified detection interface."""

    def detect(self, img: np.ndarray) -> list[Any]: ...


# ─── Adapters ───


class InsightFaceAdapter:
    """Wraps FaceAnalysis to a unified Detector interface."""

    def __init__(self, bundle: str) -> None:
        self.app = FaceAnalysis(
            name=bundle,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.app.prepare(ctx_id=0, det_size=(640, 640))
        self.active_provider = self.app.det_model.session.get_providers()[0]

    def detect(self, img: np.ndarray) -> list[Any]:
        return self.app.get(img)


class YOLOAdapter:
    """Wraps YOLOFaceDetector."""

    def __init__(self, model_path: Path) -> None:
        self.det = YOLOFaceDetector(
            model_path,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.active_provider = self.det.active_provider

    def detect(self, img: np.ndarray) -> list[Any]:
        return self.det.detect(img)


class SCRFDAdapter:
    """Wraps SCRFDDetector."""

    def __init__(self, model_path: Path) -> None:
        self.det = SCRFDDetector(
            model_path,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.active_provider = self.det.active_provider

    def detect(self, img: np.ndarray) -> list[Any]:
        return self.det.detect(img)


# ─── Test setup ───


@dataclass
class ModelSpec:
    name: str
    description: str
    loader: callable  # type: ignore[type-arg]


MODELS: list[ModelSpec] = [
    ModelSpec(
        "buffalo_s",
        "SCRFD-500MF — smallest InsightFace",
        lambda: InsightFaceAdapter("buffalo_s"),
    ),
    ModelSpec(
        "buffalo_m",
        "SCRFD-2.5G — medium InsightFace",
        lambda: InsightFaceAdapter("buffalo_m"),
    ),
    ModelSpec(
        "buffalo_l",
        "SCRFD-10GF — current production",
        lambda: InsightFaceAdapter("buffalo_l"),
    ),
    ModelSpec(
        "antelopev2",
        "SCRFD-10GF + ArcFace-R100 — newest bundle",
        lambda: InsightFaceAdapter("antelopev2"),
    ),
    ModelSpec(
        "yolov11n-face",
        "YOLOv11n-face — modern, lightweight (10MB)",
        lambda: YOLOAdapter(MODELS_CACHE / "yolov11n-face.onnx"),
    ),
    ModelSpec(
        "scrfd_34g_gnkps",
        "SCRFD-34G + keypoints — STRONGEST SCRFD (39MB, immich-app)",
        lambda: SCRFDAdapter(MODELS_CACHE / "scrfd_34g_gnkps.onnx"),
    ),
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

    header_h = 40
    cv2.rectangle(out, (0, 0), (w, header_h), (30, 30, 30), -1)
    cv2.putText(
        out, model_name, (10, 28),
        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2,
    )

    for face in faces:
        bbox = face.bbox if hasattr(face, "bbox") else face[:4]
        if isinstance(bbox, (tuple, list)):
            x1, y1, x2, y2 = (int(v) for v in bbox)
        else:
            x1, y1, x2, y2 = (int(v) for v in bbox)
        score = float(face.det_score) if hasattr(face, "det_score") else float(face.score)
        color = (0, 255, 0) if score > 0.85 else (0, 255, 255) if score > 0.6 else (0, 0, 255)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 3)
        label = f"{score:.2%}"
        (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(out, (x1, y1 - lh - 8), (x1 + lw + 6, y1), color, -1)
        cv2.putText(out, label, (x1 + 3, y1 - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
        # Landmarks (InsightFace only)
        if hasattr(face, "kps") and face.kps is not None:
            for kp in face.kps:
                cv2.circle(out, (int(kp[0]), int(kp[1])), 3, color, -1)
    return out


def benchmark_model(spec: ModelSpec, images: list[tuple[str, Path]]) -> dict[str, Any]:
    print(f"\n{'═' * 65}")
    print(f"  Testing: {spec.name}  ({spec.description})")
    print(f"{'═' * 65}")

    t_load_start = time.monotonic()
    try:
        adapter = spec.loader()
        t_load = time.monotonic() - t_load_start
        print(f"  ✓ Loaded in {t_load:.1f}s. Provider: {adapter.active_provider}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
        return {
            "model": spec.name,
            "description": spec.description,
            "loaded": False,
            "error": str(e),
        }

    # Warm-up
    if images:
        warmup = cv2.imread(str(images[0][1]))
        if warmup is not None:
            adapter.detect(warmup)

    model_dir = BENCH_DIR / spec.name
    model_dir.mkdir(parents=True, exist_ok=True)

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
        faces = adapter.detect(img)
        dt_ms = (time.monotonic() - t0) * 1000
        latencies.append(dt_ms)

        if faces:
            detected += 1
            top = max(
                faces,
                key=lambda f: float(getattr(f, "det_score", getattr(f, "score", 0))),
            )
            top_score = float(getattr(top, "det_score", getattr(top, "score", 0)))
            confidences.append(top_score)
        else:
            missed += 1

        annotated = annotate(img, faces, spec.name)
        out_dir = model_dir / person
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

    return {
        "model": spec.name,
        "description": spec.description,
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
            "p95": round(sorted(latencies)[int(len(latencies) * 0.95)], 2),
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

    (BENCH_DIR / "_full_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )

    md = ["# Full Detection Benchmark Report\n"]
    md.append(f"**Total images:** {results[0]['total_images'] if results else 0}\n")
    md.append("**Hardware:** RTX 2080 Ti · CUDAExecutionProvider\n\n")

    md.append("## Summary\n")
    md.append("| Model | Family | Detect rate | Avg ms | p95 ms | Avg conf | Notes |")
    md.append("|-------|--------|-------------|--------|--------|----------|-------|")
    for r in results:
        if not r["loaded"]:
            md.append(f"| **{r['model']}** | — | ✗ FAILED | — | — | — | {r.get('error', '')[:50]} |")
            continue
        family = "YOLO" if "yolo" in r["model"].lower() else "InsightFace"
        md.append(
            f"| **{r['model']}** "
            f"| {family} "
            f"| {r['detected']}/{r['total_images']} ({r['detection_rate']:.1%}) "
            f"| {r['latency_ms']['avg']:.1f} "
            f"| {r['latency_ms']['p95']:.1f} "
            f"| {r['confidence']['avg']:.3f} "
            f"| {r['description']} |"
        )

    md.append("\n## Output\n")
    for r in results:
        if r["loaded"]:
            md.append(f"- `test_data/benchmark/{r['model']}/<person>/<image>_detected.*`")

    (BENCH_DIR / "_full_report.md").write_text("\n".join(md))


def main() -> int:
    print("═" * 65)
    print("  Full Detection Benchmark — InsightFace + YOLO")
    print("═" * 65)

    images = collect_images()
    if not images:
        print(f"✗ No images in {WORKERS_DIR}")
        return 1

    print(f"\n▶ {len(images)} images, "
          f"{len(set(p for p, _ in images))} persons\n")

    results = []
    for spec in MODELS:
        results.append(benchmark_model(spec, images))

    # Print summary table
    print("\n" + "═" * 75)
    print("  FULL BENCHMARK SUMMARY")
    print("═" * 75)
    print(f"\n{'Model':<18} {'Family':<13} {'Detect':<10} {'Avg ms':<10} {'Avg conf':<10}")
    print("─" * 75)
    for r in results:
        if not r["loaded"]:
            print(f"{r['model']:<18} ✗ FAILED")
            continue
        family = "YOLO" if "yolo" in r["model"].lower() else "InsightFace"
        rate = f"{r['detected']}/{r['total_images']}"
        print(
            f"{r['model']:<18} "
            f"{family:<13} "
            f"{rate:<10} "
            f"{r['latency_ms']['avg']:<10.1f} "
            f"{r['confidence']['avg']:<10.3f}"
        )

    write_report(results)
    print(f"\n✓ Report: test_data/benchmark/_full_report.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
