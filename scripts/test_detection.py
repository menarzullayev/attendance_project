"""Step 1: Face DETECTION test on real worker photos.

Input:  test_data/workers/<Name>/<image>.jpg
Output: test_data/result/<Name>/<image>_detected.jpg  (bbox + score)
        test_data/result/_summary.json                 (statistics)

Run: uv run --project apps/worker-ai python scripts/test_detection.py

Or via Makefile: make test-detection
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

try:
    import cv2
    import numpy as np
    from insightface.app import FaceAnalysis  # type: ignore[import-untyped]
except ImportError as e:
    print(f"✗ Missing dependencies: {e}")
    print("  Run: cd apps/worker-ai && uv sync")
    sys.exit(1)


ROOT = Path(__file__).resolve().parent.parent
WORKERS_DIR = ROOT / "test_data" / "workers"
RESULT_DIR = ROOT / "test_data" / "result"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".JPG", ".JPEG", ".PNG"}


def annotate(img: np.ndarray, faces: list) -> np.ndarray:  # type: ignore[type-arg]
    """Draw bounding boxes + scores on a copy of the image."""
    out = img.copy()

    for idx, face in enumerate(faces):
        x1, y1, x2, y2 = (int(v) for v in face.bbox)
        score = float(face.det_score)

        # Box color: green if high-confidence, yellow if medium, red if low
        if score > 0.85:
            color = (0, 255, 0)  # BGR green
        elif score > 0.60:
            color = (0, 255, 255)  # yellow
        else:
            color = (0, 0, 255)  # red

        cv2.rectangle(out, (x1, y1), (x2, y2), color, 3)

        # Score label
        label = f"#{idx + 1}  {score:.2%}"
        (lw, lh), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(out, (x1, y1 - lh - 8), (x1 + lw + 6, y1), color, -1)
        cv2.putText(
            out,
            label,
            (x1 + 3, y1 - 5),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (0, 0, 0),
            2,
        )

        # 5-point landmarks (eyes, nose, mouth corners)
        if hasattr(face, "kps") and face.kps is not None:
            for kp in face.kps:
                cv2.circle(out, (int(kp[0]), int(kp[1])), 3, color, -1)

    return out


def load_pipeline(force_cpu: bool = False) -> FaceAnalysis:
    """Initialize InsightFace; auto-detects GPU if available."""
    import onnxruntime as ort

    available = ort.get_available_providers()
    print(f"▶ ONNX Runtime {ort.__version__}")
    print(f"  Available providers: {available}")
    print(f"  Device: {ort.get_device()}")

    if force_cpu or "CUDAExecutionProvider" not in available:
        providers = ["CPUExecutionProvider"]
        ctx_id = -1  # -1 means CPU in InsightFace
    else:
        # CUDA first, CPU fallback
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        ctx_id = 0  # GPU index 0

    print(f"▶ Loading InsightFace pipeline with providers: {providers}")
    print(f"  ctx_id={ctx_id} (-1=CPU, 0+=GPU index)")

    try:
        app = FaceAnalysis(name="buffalo_l", providers=providers)
        app.prepare(ctx_id=ctx_id, det_size=(640, 640))
        # Check what InsightFace actually selected
        if hasattr(app, "det_model") and hasattr(app.det_model, "session"):
            active = app.det_model.session.get_providers()
            print(f"  ✓ Ready. det_model providers: {active}")
        return app
    except Exception as e:
        print(f"✗ Pipeline load failed: {e}")
        sys.exit(1)


def collect_images() -> list[tuple[str, Path]]:
    """Walk workers/ and return list of (person_name, image_path)."""
    items = []
    if not WORKERS_DIR.exists():
        print(f"✗ {WORKERS_DIR} not found")
        sys.exit(1)

    for person_dir in sorted(WORKERS_DIR.iterdir()):
        if not person_dir.is_dir():
            continue
        for img_path in sorted(person_dir.iterdir()):
            if img_path.suffix in IMAGE_EXTS:
                items.append((person_dir.name, img_path))
    return items


def process_one(
    app: FaceAnalysis,
    person: str,
    src_path: Path,
) -> dict:
    """Detect faces in one image; write annotated output; return stats."""
    img = cv2.imread(str(src_path))
    if img is None:
        return {
            "person": person,
            "file": src_path.name,
            "ok": False,
            "error": "cannot decode image",
        }

    start = time.monotonic()
    faces = app.get(img)
    elapsed_ms = (time.monotonic() - start) * 1000

    # Annotate + save
    annotated = annotate(img, faces)
    out_dir = RESULT_DIR / person
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{src_path.stem}_detected{src_path.suffix.lower()}"
    cv2.imwrite(str(out_path), annotated)

    h, w = img.shape[:2]
    return {
        "person": person,
        "file": src_path.name,
        "ok": True,
        "image_size": [w, h],
        "faces_detected": len(faces),
        "elapsed_ms": round(elapsed_ms, 2),
        "faces": [
            {
                "bbox": [int(v) for v in f.bbox],
                "det_score": round(float(f.det_score), 4),
            }
            for f in faces
        ],
        "output": str(out_path.relative_to(ROOT)),
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--cpu", action="store_true", help="Force CPU mode")
    args = parser.parse_args()

    print("═══════════════════════════════════════════════════════════")
    print("  Attendance Face Detection Test (Step 1: Detection only)")
    print("═══════════════════════════════════════════════════════════\n")

    app = load_pipeline(force_cpu=args.cpu)
    images = collect_images()
    if not images:
        print(f"✗ No images found in {WORKERS_DIR}")
        return 1

    print(f"\n▶ Found {len(images)} images across {len(set(p for p, _ in images))} persons")
    print(f"▶ Output: {RESULT_DIR}/\n")

    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    for person, src_path in images:
        result = process_one(app, person, src_path)
        results.append(result)

        if result["ok"]:
            n = result["faces_detected"]
            ms = result["elapsed_ms"]
            symbol = "✓" if n > 0 else "⚠"
            print(
                f"  {symbol} {person}/{src_path.name:30s}  "
                f"faces={n}  {ms:6.1f} ms"
            )
        else:
            print(f"  ✗ {person}/{src_path.name}  {result['error']}")

    # Summary
    total = len(results)
    ok = sum(1 for r in results if r["ok"])
    with_face = sum(1 for r in results if r["ok"] and r["faces_detected"] > 0)
    multi_face = sum(1 for r in results if r["ok"] and r["faces_detected"] > 1)
    avg_ms = sum(r["elapsed_ms"] for r in results if r["ok"]) / ok if ok else 0

    summary = {
        "total_images": total,
        "processed_ok": ok,
        "with_face_detected": with_face,
        "multi_face_images": multi_face,
        "no_face_images": ok - with_face,
        "avg_detection_ms": round(avg_ms, 2),
        "results": results,
    }

    summary_path = RESULT_DIR / "_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    print("\n═══════════════════════════════════════════════════════════")
    print("  SUMMARY")
    print("═══════════════════════════════════════════════════════════")
    print(f"  Total images:        {total}")
    print(f"  Successfully processed: {ok}")
    print(f"  Faces detected:      {with_face}/{ok}  ({100 * with_face // ok if ok else 0}%)")
    print(f"  Multiple faces:      {multi_face}")
    print(f"  No face detected:    {ok - with_face}")
    print(f"  Average latency:     {avg_ms:.1f} ms")
    print(f"\n  Annotated images:    {RESULT_DIR}/<person>/<image>_detected.*")
    print(f"  JSON summary:        {summary_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
