"""Evaluate detection models on real datasets with ground-truth annotations.

Datasets:
- /srv/nfs/data/pictures   (847 images, 1693 heads)
- /srv/nfs/data/pictures2  (400 images, 495 heads)
- /srv/nfs/data/pictures3  (507 images, 637 heads)

Annotation format (result.json):
{
  "schema_version": "1.0",
  "images": [
    {
      "file_name": "...",
      "width": W, "height": H,
      "persons": [
        {
          "person_id": int,
          "bbox": {x, y, w, h},        # full body
          "age": int, "gender": str,
          "head": {
            "bbox": {x, y, w, h},      # head
            "face": {"bbox": ...} | null
          }
        }
      ]
    }
  ]
}

For each detection model, we compute:
  - Recall:    detected / total_gt
  - Precision: true_positives / total_predicted
  - F1:        2·P·R / (P+R)
  - Avg IoU:   bbox quality
  - Latency:   ms/image

Matching: predicted face bbox vs ground-truth head bbox (IoU ≥ 0.3 since
face is smaller than head and lives inside head box).
"""

from __future__ import annotations

import argparse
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
DATASETS = [
    Path("/srv/nfs/data/pictures"),
    Path("/srv/nfs/data/pictures2"),
    Path("/srv/nfs/data/pictures3"),
]
OUT_DIR = ROOT / "test_data" / "real_eval"
MODELS_CACHE = Path.home() / ".cache" / "sas_models"

# IoU threshold for matching detected face to GT head bbox
# Use 0.3 since face is smaller than head and lies inside it
IOU_THRESHOLD = 0.3

# Save annotated debug images for every Nth image
DEBUG_EVERY = 50


# ─── Adapters ───


class InsightFaceAdapter:
    def __init__(self, bundle: str) -> None:
        self.app = FaceAnalysis(
            name=bundle,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.app.prepare(ctx_id=0, det_size=(640, 640))
        self.active = self.app.det_model.session.get_providers()[0]

    def detect(self, img: np.ndarray) -> list[tuple[float, float, float, float, float]]:
        faces = self.app.get(img)
        return [
            (float(f.bbox[0]), float(f.bbox[1]), float(f.bbox[2]), float(f.bbox[3]), float(f.det_score))
            for f in faces
        ]


class YOLOAdapter:
    def __init__(self, model_path: Path, conf_thresh: float = 0.25) -> None:
        self.det = YOLOFaceDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.active = self.det.active_provider

    def detect(self, img: np.ndarray) -> list[tuple[float, float, float, float, float]]:
        return [(float(f.x1), float(f.y1), float(f.x2), float(f.y2), float(f.score)) for f in self.det.detect(img)]


class SCRFDAdapter:
    def __init__(self, model_path: Path, conf_thresh: float = 0.4) -> None:
        self.det = SCRFDDetector(
            model_path,
            conf_thresh=conf_thresh,
            providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
        )
        self.active = self.det.active_provider

    def detect(self, img: np.ndarray) -> list[tuple[float, float, float, float, float]]:
        return [(float(f.bbox[0]), float(f.bbox[1]), float(f.bbox[2]), float(f.bbox[3]), float(f.score)) for f in self.det.detect(img)]


@dataclass
class ModelSpec:
    name: str
    description: str
    loader: Callable[[], Any]


MODELS: list[ModelSpec] = [
    ModelSpec("buffalo_s",  "SCRFD-500MF", lambda: InsightFaceAdapter("buffalo_s")),
    ModelSpec("buffalo_m",  "SCRFD-2.5G", lambda: InsightFaceAdapter("buffalo_m")),
    ModelSpec("buffalo_l",  "SCRFD-10G (current)", lambda: InsightFaceAdapter("buffalo_l")),
    ModelSpec("antelopev2", "SCRFD-10G+R100", lambda: InsightFaceAdapter("antelopev2")),
    ModelSpec("yolov11n-face", "YOLOv11n-face (10MB)", lambda: YOLOAdapter(MODELS_CACHE / "yolov11n-face.onnx", conf_thresh=0.25)),
    ModelSpec("scrfd_34g_gnkps", "SCRFD-34G+kps (39MB)", lambda: SCRFDAdapter(MODELS_CACHE / "scrfd_34g_gnkps.onnx", conf_thresh=0.4)),
]


# ─── GT loading + matching ───


def load_ground_truth(ds_dir: Path) -> dict[str, list[tuple[float, float, float, float]]]:
    """Load head bboxes per image. Returns {filename: [(x1,y1,x2,y2), ...]}."""
    with (ds_dir / "result.json").open() as f:
        data = json.load(f)

    gt: dict[str, list[tuple[float, float, float, float]]] = {}
    for img_entry in data["images"]:
        boxes = []
        for person in img_entry.get("persons", []):
            head = person.get("head")
            if head is None:
                continue
            bb = head.get("bbox")
            if bb is None:
                continue
            x, y, w, h = bb["x"], bb["y"], bb["w"], bb["h"]
            boxes.append((float(x), float(y), float(x + w), float(y + h)))
        gt[img_entry["file_name"]] = boxes
    return gt


def iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    a_area = (ax2 - ax1) * (ay2 - ay1)
    b_area = (bx2 - bx1) * (by2 - by1)
    return inter / (a_area + b_area - inter)


def face_in_head_score(
    face: tuple[float, float, float, float],
    head: tuple[float, float, float, float],
) -> float:
    """Containment metric: how much of face is inside head.

    Returns: intersection_area / face_area  (range 0..1)
    A score of 1.0 means face is fully inside head.
    A score of 0.7+ is a strong match.
    """
    fx1, fy1, fx2, fy2 = face
    hx1, hy1, hx2, hy2 = head
    ix1 = max(fx1, hx1)
    iy1 = max(fy1, hy1)
    ix2 = min(fx2, hx2)
    iy2 = min(fy2, hy2)
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    face_area = max(1e-9, (fx2 - fx1) * (fy2 - fy1))
    return inter / face_area


def match_predictions(
    gt_boxes: list[tuple[float, float, float, float]],
    pred_boxes: list[tuple[float, float, float, float, float]],
    iou_threshold: float = IOU_THRESHOLD,
    containment_threshold: float = 0.5,
) -> tuple[int, int, int, list[float]]:
    """Greedy bipartite matching.

    A prediction matches a GT head if EITHER:
      - face is mostly inside head (containment ≥ 0.5), OR
      - IoU ≥ iou_threshold (fallback for tight predictions)

    This handles face-vs-head correctly: faces detect by our models are
    smaller than head boxes in GT.

    Returns: (TP, FP, FN, ious_of_matched)
    """
    n_gt = len(gt_boxes)
    n_pred = len(pred_boxes)

    if n_gt == 0:
        return 0, n_pred, 0, []
    if n_pred == 0:
        return 0, 0, n_gt, []

    # Score matrix: max(iou, containment) — using containment as primary
    matrix = np.zeros((n_pred, n_gt), dtype=np.float32)
    iou_matrix = np.zeros((n_pred, n_gt), dtype=np.float32)
    for i, pb in enumerate(pred_boxes):
        for j, gb in enumerate(gt_boxes):
            cont = face_in_head_score(pb[:4], gb)
            ii = iou(pb[:4], gb)
            iou_matrix[i, j] = ii
            # Take whichever signal is stronger
            if cont >= containment_threshold:
                matrix[i, j] = max(cont, ii)
            elif ii >= iou_threshold:
                matrix[i, j] = ii
            else:
                matrix[i, j] = 0.0

    matched_gt: set[int] = set()
    matched_pred: set[int] = set()
    ious: list[float] = []

    while True:
        i, j = np.unravel_index(matrix.argmax(), matrix.shape)
        best = float(matrix[i, j])
        if best < min(iou_threshold, containment_threshold):
            break
        if int(i) in matched_pred or int(j) in matched_gt:
            matrix[i, j] = -1
            continue
        matched_pred.add(int(i))
        matched_gt.add(int(j))
        ious.append(float(iou_matrix[i, j]))
        matrix[i, :] = -1
        matrix[:, j] = -1

    tp = len(matched_pred)
    fp = n_pred - tp
    fn = n_gt - len(matched_gt)
    return tp, fp, fn, ious


def annotate_debug(
    img: np.ndarray,
    gt_boxes: list[tuple[float, float, float, float]],
    pred_boxes: list[tuple[float, float, float, float, float]],
    model_name: str,
    tp: int,
    fp: int,
    fn: int,
    latency_ms: float,
) -> np.ndarray:
    """Draw GT (green) + predictions (red/yellow) for visual debugging."""
    out = img.copy()
    h, w = out.shape[:2]
    font_scale = max(0.5, min(1.5, w / 1500))
    thickness = max(2, int(w / 800))

    # Header
    header_h = int(font_scale * 40)
    cv2.rectangle(out, (0, 0), (w, header_h), (30, 30, 30), -1)
    label = f"{model_name}  TP={tp} FP={fp} FN={fn}  {latency_ms:.1f}ms"
    cv2.putText(out, label, (10, header_h - 10), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 255, 255), thickness)

    # GT in green (filled top-left mark)
    for (x1, y1, x2, y2) in gt_boxes:
        cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), (0, 200, 0), max(1, thickness - 1))

    # Predictions in red or yellow based on score
    for (x1, y1, x2, y2, score) in pred_boxes:
        color = (0, 255, 255) if score > 0.7 else (0, 0, 255)
        cv2.rectangle(out, (int(x1), int(y1)), (int(x2), int(y2)), color, max(1, thickness - 1))

    return out


def evaluate_model(
    spec: ModelSpec, datasets: list[tuple[Path, dict, dict]]
) -> dict[str, Any]:
    """Run model across all datasets. datasets = [(ds_dir, gt_dict, images_list)]."""
    print(f"\n{'═' * 70}")
    print(f"  {spec.name}  ({spec.description})")
    print(f"{'═' * 70}")

    t0 = time.monotonic()
    try:
        adapter = spec.loader()
        load_s = time.monotonic() - t0
        print(f"  Loaded in {load_s:.1f}s  ·  {adapter.active}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
        return {"model": spec.name, "loaded": False, "error": str(e)}

    # Warm-up
    for ds_dir, _, images in datasets:
        if images:
            warm = cv2.imread(str(ds_dir / "images" / images[0]))
            if warm is not None:
                adapter.detect(warm)
                break

    model_dir = OUT_DIR / spec.name
    model_dir.mkdir(parents=True, exist_ok=True)

    per_dataset = []
    overall_tp = overall_fp = overall_fn = 0
    overall_lat: list[float] = []
    overall_ious: list[float] = []

    for ds_dir, gt, images in datasets:
        ds_name = ds_dir.name
        print(f"\n  → {ds_name} ({len(images)} images)")

        ds_tp = ds_fp = ds_fn = 0
        ds_lat: list[float] = []
        ds_ious: list[float] = []

        debug_dir = model_dir / ds_name
        debug_dir.mkdir(parents=True, exist_ok=True)

        for idx, img_name in enumerate(images):
            img_path = ds_dir / "images" / img_name
            img = cv2.imread(str(img_path))
            if img is None:
                continue

            gt_boxes = gt.get(img_name, [])

            t_start = time.monotonic()
            preds = adapter.detect(img)
            dt_ms = (time.monotonic() - t_start) * 1000
            ds_lat.append(dt_ms)
            overall_lat.append(dt_ms)

            tp, fp, fn, ious = match_predictions(gt_boxes, preds)
            ds_tp += tp
            ds_fp += fp
            ds_fn += fn
            ds_ious.extend(ious)

            # Save debug image every Nth
            if idx % DEBUG_EVERY == 0:
                annotated = annotate_debug(img, gt_boxes, preds, spec.name, tp, fp, fn, dt_ms)
                cv2.imwrite(str(debug_dir / f"{idx:04d}_{img_name}"), annotated)

            if (idx + 1) % 100 == 0:
                print(f"    {idx + 1}/{len(images)} processed  ({ds_tp}TP {ds_fp}FP {ds_fn}FN so far)")

        n_gt = ds_tp + ds_fn
        n_pred = ds_tp + ds_fp
        recall = ds_tp / n_gt if n_gt else 0.0
        precision = ds_tp / n_pred if n_pred else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

        per_dataset.append({
            "dataset": ds_name,
            "images": len(images),
            "gt_heads": n_gt,
            "tp": ds_tp, "fp": ds_fp, "fn": ds_fn,
            "recall": round(recall, 4),
            "precision": round(precision, 4),
            "f1": round(f1, 4),
            "avg_iou": round(statistics.mean(ds_ious), 4) if ds_ious else 0,
            "avg_ms": round(statistics.mean(ds_lat), 2),
            "median_ms": round(statistics.median(ds_lat), 2),
        })

        overall_tp += ds_tp
        overall_fp += ds_fp
        overall_fn += ds_fn
        overall_ious.extend(ds_ious)

        print(
            f"    DONE  recall={recall:.2%}  precision={precision:.2%}  F1={f1:.4f}  "
            f"avg_iou={statistics.mean(ds_ious) if ds_ious else 0:.3f}  "
            f"avg_ms={statistics.mean(ds_lat):.1f}"
        )

    total_gt = overall_tp + overall_fn
    total_pred = overall_tp + overall_fp
    overall_recall = overall_tp / total_gt if total_gt else 0.0
    overall_precision = overall_tp / total_pred if total_pred else 0.0
    overall_f1 = 2 * overall_precision * overall_recall / (overall_precision + overall_recall) if (overall_precision + overall_recall) else 0.0

    return {
        "model": spec.name,
        "description": spec.description,
        "loaded": True,
        "per_dataset": per_dataset,
        "overall": {
            "total_images": sum(d["images"] for d in per_dataset),
            "gt_heads": total_gt,
            "tp": overall_tp, "fp": overall_fp, "fn": overall_fn,
            "recall": round(overall_recall, 4),
            "precision": round(overall_precision, 4),
            "f1": round(overall_f1, 4),
            "avg_iou": round(statistics.mean(overall_ious), 4) if overall_ious else 0,
            "avg_ms": round(statistics.mean(overall_lat), 2),
            "median_ms": round(statistics.median(overall_lat), 2),
            "p95_ms": round(sorted(overall_lat)[int(len(overall_lat) * 0.95)], 2) if overall_lat else 0,
        },
    }


def write_report(results: list[dict]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    (OUT_DIR / "_results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False)
    )

    md = ["# Real Dataset Evaluation\n"]
    md.append(f"**Total images:** {results[0]['overall']['total_images'] if results else 0}")
    md.append(f"**Total GT heads:** {results[0]['overall']['gt_heads'] if results else 0}")
    md.append(f"**IoU threshold:** {IOU_THRESHOLD}")
    md.append(f"**Hardware:** RTX 2080 Ti · GPU mode\n")

    md.append("## Overall comparison\n")
    md.append("| Model | Recall | Precision | F1 | Avg IoU | Avg ms | p95 ms |")
    md.append("|-------|--------|-----------|-----|---------|--------|--------|")
    for r in results:
        if not r["loaded"]:
            md.append(f"| **{r['model']}** | ✗ FAILED |")
            continue
        o = r["overall"]
        md.append(
            f"| **{r['model']}** "
            f"| {o['recall']:.2%} "
            f"| {o['precision']:.2%} "
            f"| {o['f1']:.4f} "
            f"| {o['avg_iou']:.3f} "
            f"| {o['avg_ms']:.1f} "
            f"| {o['p95_ms']:.1f} |"
        )

    for r in results:
        if not r["loaded"]:
            continue
        md.append(f"\n## {r['model']} — per-dataset\n")
        md.append("| Dataset | Images | GT | TP | FP | FN | Recall | Precision | F1 | Avg ms |")
        md.append("|---------|--------|-----|-----|-----|-----|--------|-----------|-----|--------|")
        for d in r["per_dataset"]:
            md.append(
                f"| {d['dataset']} | {d['images']} | {d['gt_heads']} "
                f"| {d['tp']} | {d['fp']} | {d['fn']} "
                f"| {d['recall']:.2%} | {d['precision']:.2%} | {d['f1']:.4f} "
                f"| {d['avg_ms']:.1f} |"
            )

    md.append("\n## Debug images\n")
    md.append("Annotated samples (every 50th image) saved to:")
    md.append("```")
    md.append("test_data/real_eval/<model>/<dataset>/NNNN_<filename>.jpg")
    md.append("```")
    md.append("Green = ground-truth head box, Yellow/Red = detection (yellow if score >0.7).")

    (OUT_DIR / "_report.md").write_text("\n".join(md))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None, help="Limit images per dataset")
    parser.add_argument("--datasets", nargs="+", default=None, help="Subset of datasets to run")
    args = parser.parse_args()

    print("═" * 70)
    print("  Real Dataset Evaluation — 6 detection models")
    print("═" * 70)

    datasets = []
    for ds_dir in DATASETS:
        if args.datasets and ds_dir.name not in args.datasets:
            continue
        if not (ds_dir / "result.json").exists():
            print(f"  ⚠ Skipping {ds_dir} (no result.json)")
            continue
        gt = load_ground_truth(ds_dir)
        images = sorted((ds_dir / "images").iterdir())
        images = [p.name for p in images if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
        if args.limit:
            images = images[: args.limit]
        datasets.append((ds_dir, gt, images))
        total_gt = sum(len(v) for v in gt.values())
        print(f"  • {ds_dir.name:<14} {len(images)} images, {total_gt} GT heads")

    if not datasets:
        print("✗ No datasets loaded")
        return 1

    if OUT_DIR.exists():
        import shutil
        shutil.rmtree(OUT_DIR)

    results = []
    for spec in MODELS:
        results.append(evaluate_model(spec, datasets))

    # Summary
    print("\n" + "═" * 90)
    print("  FINAL RANKING (by F1)")
    print("═" * 90)
    successful = [r for r in results if r["loaded"]]
    successful.sort(key=lambda r: r["overall"]["f1"], reverse=True)

    print(f"\n{'Rank':<6} {'Model':<20} {'Recall':<10} {'Precision':<12} {'F1':<10} {'Avg ms':<10}")
    print("─" * 90)
    for rank, r in enumerate(successful, 1):
        o = r["overall"]
        print(
            f"{rank:<6} {r['model']:<20} "
            f"{o['recall']:.2%}{'':<3} "
            f"{o['precision']:.2%}{'':<5} "
            f"{o['f1']:.4f}{'':<3} "
            f"{o['avg_ms']:<10.1f}"
        )

    write_report(results)
    print(f"\n✓ Report: {OUT_DIR}/_report.md")
    print(f"✓ JSON:   {OUT_DIR}/_results.json")
    print(f"✓ Debug images (every 50th): {OUT_DIR}/<model>/<dataset>/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
