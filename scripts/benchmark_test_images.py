"""Benchmark all 6 detection models on test_data/test_images/.

Includes challenging scenarios:
- Group photos (10-180+ people)
- Side angles
- Far distance
- Crowded scenes
- Aerial/top-down views
- Single faces in various conditions

Output:
  test_data/test_results/<model>/<image>_detected.<ext>
  test_data/test_results/_comparison.html (side-by-side viewer)
  test_data/test_results/_summary.json
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np
from insightface.app import FaceAnalysis  # type: ignore[import-untyped]

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scrfd_detector import SCRFDDetector  # noqa: E402
from yolo_face_detector import YOLOFaceDetector  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent
IMAGES_DIR = ROOT / "test_data" / "test_images"
OUT_DIR = ROOT / "test_data" / "test_results"
MODELS_CACHE = Path.home() / ".cache" / "sas_models"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".JPG", ".JPEG", ".PNG", ".WEBP"}


# ─── Adapters ───


class InsightFaceAdapter:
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
    def __init__(self, model_path: Path, conf_thresh: float = 0.25) -> None:
        self.det = YOLOFaceDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.active_provider = self.det.active_provider

    def detect(self, img: np.ndarray) -> list[Any]:
        return self.det.detect(img)


class SCRFDAdapter:
    def __init__(self, model_path: Path, conf_thresh: float = 0.5) -> None:
        self.det = SCRFDDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.active_provider = self.det.active_provider

    def detect(self, img: np.ndarray) -> list[Any]:
        return self.det.detect(img)


@dataclass
class ModelSpec:
    name: str
    description: str
    loader: Callable[[], Any]


MODELS: list[ModelSpec] = [
    ModelSpec(
        "buffalo_s",
        "SCRFD-500MF",
        lambda: InsightFaceAdapter("buffalo_s"),
    ),
    ModelSpec(
        "buffalo_m",
        "SCRFD-2.5G",
        lambda: InsightFaceAdapter("buffalo_m"),
    ),
    ModelSpec(
        "buffalo_l",
        "SCRFD-10G (current production)",
        lambda: InsightFaceAdapter("buffalo_l"),
    ),
    ModelSpec(
        "antelopev2",
        "SCRFD-10G + ArcFace-R100",
        lambda: InsightFaceAdapter("antelopev2"),
    ),
    ModelSpec(
        "yolov11n-face",
        "YOLOv11n-face (lightweight 10MB)",
        lambda: YOLOAdapter(MODELS_CACHE / "yolov11n-face.onnx", conf_thresh=0.25),
    ),
    ModelSpec(
        "scrfd_34g_gnkps",
        "SCRFD-34G + keypoints (39MB, immich-app)",
        lambda: SCRFDAdapter(MODELS_CACHE / "scrfd_34g_gnkps.onnx", conf_thresh=0.4),
    ),
]


def collect_images() -> list[Path]:
    return sorted(p for p in IMAGES_DIR.iterdir() if p.suffix in IMAGE_EXTS)


def annotate(
    img: np.ndarray, faces: list, model_name: str, latency_ms: float
) -> np.ndarray:  # type: ignore[type-arg]
    out = img.copy()
    h, w = out.shape[:2]

    # Dynamic font size based on image dimensions
    font_scale = max(0.5, min(1.5, w / 1500))
    thickness = max(2, int(w / 800))

    # Header
    header_h = max(40, int(font_scale * 50))
    cv2.rectangle(out, (0, 0), (w, header_h), (30, 30, 30), -1)
    label = f"{model_name}  |  faces={len(faces)}  |  {latency_ms:.1f}ms"
    cv2.putText(
        out, label, (10, header_h - 12),
        cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 255, 255), thickness,
    )

    for face in faces:
        bbox = face.bbox if hasattr(face, "bbox") else face[:4]
        x1, y1, x2, y2 = (int(v) for v in bbox)
        score = float(getattr(face, "det_score", getattr(face, "score", 0)))

        color = (0, 255, 0) if score > 0.85 else (0, 255, 255) if score > 0.6 else (0, 0, 255)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, max(1, thickness // 2))

        # Confidence label (only if face is big enough)
        face_w = x2 - x1
        if face_w > 40:
            s_label = f"{score:.0%}"
            label_font = max(0.3, min(0.7, face_w / 200))
            (lw, lh), _ = cv2.getTextSize(s_label, cv2.FONT_HERSHEY_SIMPLEX, label_font, 1)
            cv2.rectangle(out, (x1, y1 - lh - 4), (x1 + lw + 4, y1), color, -1)
            cv2.putText(
                out, s_label, (x1 + 2, y1 - 3),
                cv2.FONT_HERSHEY_SIMPLEX, label_font, (0, 0, 0), 1,
            )

        # Landmarks (SCRFD/InsightFace only)
        if hasattr(face, "kps") and face.kps is not None and face_w > 30:
            for kp in face.kps:
                cv2.circle(out, (int(kp[0]), int(kp[1])), max(1, thickness // 3), color, -1)

    return out


def benchmark_model(spec: ModelSpec, images: list[Path]) -> dict[str, Any]:
    print(f"\n{'═' * 70}")
    print(f"  {spec.name}  ({spec.description})")
    print(f"{'═' * 70}")

    t_load = time.monotonic()
    try:
        adapter = spec.loader()
        load_s = time.monotonic() - t_load
        print(f"  Loaded in {load_s:.1f}s  ·  {adapter.active_provider}")
    except Exception as e:
        print(f"  ✗ Load failed: {e}")
        return {"model": spec.name, "loaded": False, "error": str(e)}

    # Warm-up (preload kernels)
    if images:
        warmup = cv2.imread(str(images[0]))
        if warmup is not None:
            adapter.detect(warmup)

    model_dir = OUT_DIR / spec.name
    model_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    latencies: list[float] = []
    face_counts: list[int] = []

    for img_path in images:
        img = cv2.imread(str(img_path))
        if img is None:
            print(f"  ⚠ Failed to read: {img_path.name}")
            continue

        t0 = time.monotonic()
        faces = adapter.detect(img)
        dt_ms = (time.monotonic() - t0) * 1000

        latencies.append(dt_ms)
        face_counts.append(len(faces))

        annotated = annotate(img, faces, spec.name, dt_ms)
        out_name = f"{img_path.stem}_detected{img_path.suffix.lower()}"
        if out_name.endswith(".webp"):
            out_name = out_name.replace(".webp", ".jpg")  # better compatibility
        out_path = model_dir / out_name
        cv2.imwrite(str(out_path), annotated)

        confidences = [
            float(getattr(f, "det_score", getattr(f, "score", 0))) for f in faces
        ]
        results.append({
            "file": img_path.name,
            "faces": len(faces),
            "latency_ms": round(dt_ms, 2),
            "min_conf": round(min(confidences), 3) if confidences else None,
            "max_conf": round(max(confidences), 3) if confidences else None,
            "image_size": [img.shape[1], img.shape[0]],
        })

        marker = "✓" if faces else "—"
        print(
            f"  {marker} {img_path.name:30s}  "
            f"faces={len(faces):3d}  "
            f"{dt_ms:6.1f}ms"
        )

    return {
        "model": spec.name,
        "description": spec.description,
        "loaded": True,
        "total_images": len(results),
        "total_faces": sum(face_counts),
        "images_with_face": sum(1 for c in face_counts if c > 0),
        "images_no_face": sum(1 for c in face_counts if c == 0),
        "max_faces_in_image": max(face_counts) if face_counts else 0,
        "latency_ms": {
            "min": round(min(latencies), 2),
            "max": round(max(latencies), 2),
            "avg": round(statistics.mean(latencies), 2),
            "median": round(statistics.median(latencies), 2),
        },
        "per_image": results,
    }


def write_html_comparison(results: list[dict]) -> None:
    """Generate side-by-side HTML viewer for visual review."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    models = [r for r in results if r["loaded"]]

    # Get all image names from first model
    if not models:
        return
    image_names = [item["file"] for item in models[0]["per_image"]]

    html = ["<!DOCTYPE html>"]
    html.append("<html><head><meta charset='utf-8'>")
    html.append("<title>Attendance Detection Comparison</title>")
    html.append("<style>")
    html.append("body { font-family: -apple-system, sans-serif; margin: 0; padding: 20px; background: #f5f5f7; }")
    html.append("h1 { font-size: 28px; margin: 0 0 20px 0; }")
    html.append(".image-row { background: white; padding: 16px; margin-bottom: 24px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }")
    html.append(".image-row h3 { margin: 0 0 12px 0; font-size: 18px; }")
    html.append(".grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }")
    html.append(".cell { text-align: center; }")
    html.append(".cell img { max-width: 100%; max-height: 400px; border: 1px solid #ddd; border-radius: 8px; }")
    html.append(".cell .label { font-size: 13px; color: #555; margin-top: 6px; font-family: monospace; }")
    html.append("table { width: 100%; border-collapse: collapse; margin-bottom: 30px; }")
    html.append("th, td { padding: 8px 12px; border-bottom: 1px solid #ddd; text-align: left; font-size: 13px; }")
    html.append("th { background: #fafafa; font-weight: 600; }")
    html.append(".no-face { color: #999; font-style: italic; }")
    html.append("</style></head><body>")

    html.append("<h1>Attendance Face Detection — 6 Models Comparison</h1>")

    # Summary table
    html.append("<table>")
    html.append("<tr><th>Model</th><th>Total faces</th><th>Img with face</th><th>Img no face</th><th>Max faces</th><th>Avg ms</th></tr>")
    for r in models:
        html.append(
            f"<tr><td><b>{r['model']}</b></td>"
            f"<td>{r['total_faces']}</td>"
            f"<td>{r['images_with_face']}/{r['total_images']}</td>"
            f"<td>{r['images_no_face']}</td>"
            f"<td>{r['max_faces_in_image']}</td>"
            f"<td>{r['latency_ms']['avg']:.1f}</td></tr>"
        )
    html.append("</table>")

    # Per-image comparison
    for img_name in image_names:
        html.append(f"<div class='image-row'>")
        html.append(f"<h3>{img_name}</h3>")
        html.append("<div class='grid'>")
        for r in models:
            entry = next((p for p in r["per_image"] if p["file"] == img_name), None)
            if entry is None:
                continue
            out_name = img_name.rsplit(".", 1)[0] + "_detected." + img_name.rsplit(".", 1)[1].lower()
            if out_name.endswith(".webp"):
                out_name = out_name.replace(".webp", ".jpg")
            rel = f"{r['model']}/{out_name}"
            face_text = f"{entry['faces']} face(s)" if entry["faces"] > 0 else "no face"
            css = "" if entry["faces"] > 0 else " class='no-face'"
            html.append(
                f"<div class='cell'>"
                f"<img src='{rel}' alt='{r['model']}' loading='lazy'>"
                f"<div class='label'><b>{r['model']}</b><br>"
                f"<span{css}>{face_text}</span> · {entry['latency_ms']:.1f}ms</div>"
                f"</div>"
            )
        html.append("</div></div>")

    html.append("</body></html>")

    (OUT_DIR / "_comparison.html").write_text("\n".join(html))


def main() -> int:
    print("═" * 70)
    print("  Attendance Detection Benchmark on TEST IMAGES (challenging cases)")
    print("═" * 70)

    images = collect_images()
    print(f"\n▶ Found {len(images)} test images in {IMAGES_DIR}\n")

    if not images:
        return 1

    if OUT_DIR.exists():
        import shutil
        shutil.rmtree(OUT_DIR)

    results = []
    for spec in MODELS:
        results.append(benchmark_model(spec, images))

    # Summary
    print("\n" + "═" * 90)
    print("  TEST IMAGES SUMMARY")
    print("═" * 90)
    print(f"\n{'Model':<20} {'Total faces':<13} {'Img w/face':<13} {'Max in img':<13} {'Avg ms':<10}")
    print("─" * 90)
    for r in results:
        if not r["loaded"]:
            print(f"{r['model']:<20} ✗ FAILED")
            continue
        print(
            f"{r['model']:<20} "
            f"{r['total_faces']:<13} "
            f"{r['images_with_face']}/{r['total_images']:<10} "
            f"{r['max_faces_in_image']:<13} "
            f"{r['latency_ms']['avg']:<10.1f}"
        )

    (OUT_DIR / "_summary.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )
    write_html_comparison(results)

    print(f"\n✓ Annotated images: test_data/test_results/<model>/")
    print(f"✓ Visual comparison: test_data/test_results/_comparison.html")
    print(f"✓ Summary JSON:      test_data/test_results/_summary.json")
    print("\n  Open the HTML in browser for side-by-side review.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
