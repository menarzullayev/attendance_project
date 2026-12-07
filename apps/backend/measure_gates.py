"""Measure real face-size and frontality distributions from saved snapshots.

Picking AI_MIN_FACE_PX / AI_MIN_FACE_FRONTALITY by intuition is how you lose
half the attendance without noticing. Snapshots are the best-confidence frame
of each recorded visit, so re-running detection over them shows exactly what a
candidate threshold would have thrown away.

    ATTENDANCE_HOME=... ATTENDANCE_ENV_FILE=in.env .venv/bin/python measure_gates.py [N]
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config.settings import get_settings
from pipeline.detector_registry import build_detector
from pipeline.face_pipeline import frontality
from pipeline.landmark_estimator import build_landmark_estimator
from pipeline.model_paths import insightface_models_dir


def percentiles(values: list[float], label: str, fmt: str = "{:.0f}") -> None:
    if not values:
        print(f"  {label}: no data")
        return
    arr = np.array(values)
    pcts = [1, 5, 10, 25, 50, 75, 90, 99]
    cells = "  ".join(f"p{p}={fmt.format(np.percentile(arr, p))}" for p in pcts)
    print(
        f"  {label}  n={len(arr)}  min={fmt.format(arr.min())}  {cells}  max={fmt.format(arr.max())}"
    )


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    settings = get_settings()
    root = Path(settings.STORAGE_LOCAL_PATH)
    files = sorted(root.rglob("*.jpg"))[:limit]
    if not files:
        print(f"no snapshots under {root}")
        return 1

    print(f"analysing {len(files)} snapshots from {root}")
    detector = build_detector(settings.DETECTION_MODEL, conf_thresh=settings.AI_DETECTION_THRESHOLD)
    lmk_est = None
    if not detector.has_landmarks:
        lmk_est = build_landmark_estimator(models_cache=insightface_models_dir())

    sizes: list[float] = []
    fronts: list[float] = []
    scores: list[float] = []
    frame_shapes: set[tuple[int, int]] = set()
    no_face = 0

    for path in files:
        img = cv2.imread(str(path))
        if img is None:
            continue
        frame_shapes.add(img.shape[:2])
        dets = detector.detect(img)
        if not dets:
            no_face += 1
            continue
        # The snapshot is centred on one recognised person: take the largest box.
        d = max(dets, key=lambda x: min(x.width, x.height))
        sizes.append(float(min(d.width, d.height)))
        scores.append(float(d.score))
        lmk = d.landmarks
        if lmk is None:
            assert lmk_est is not None, "detector has no landmarks and no estimator was built"
            lmk = lmk_est.estimate(img, d.bbox)
        fronts.append(frontality(np.asarray(lmk, dtype=np.float32)))

    print(f"\nframe resolutions seen: {sorted(frame_shapes)}")
    print(f"snapshots with no detection on re-run: {no_face}\n")

    percentiles(sizes, "face min-side px ")
    percentiles(scores, "detection score  ", "{:.3f}")
    percentiles(fronts, "frontality       ", "{:.3f}")

    n = len(sizes)
    if not n:
        return 1

    print("\nrejection cost if AI_MIN_FACE_PX were set to:")
    for px in (40, 42, 44, 46, 48, 50, 55, 60):
        lost = sum(1 for s in sizes if s < px)
        print(f"   {px:4d} px  →  {lost:4d}/{n}  ({100.0 * lost / n:5.1f}% of recorded visits)")

    print("\nrejection cost if AI_MIN_FACE_FRONTALITY were set to:")
    for f in (0.02, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35):
        lost = sum(1 for v in fronts if v < f)
        print(f"   {f:.2f}     →  {lost:4d}/{n}  ({100.0 * lost / n:5.1f}% of recorded visits)")

    print("\ncombined rejection (both gates):")
    for px, f in ((40, 0.10), (42, 0.15), (44, 0.20), (46, 0.25)):
        lost = sum(1 for s, v in zip(sizes, fronts, strict=True) if s < px or v < f)
        print(f"   px>={px:3d} & front>={f:.2f}  →  {lost:4d}/{n}  ({100.0 * lost / n:5.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
