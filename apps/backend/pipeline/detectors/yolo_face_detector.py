"""Pure ONNX Runtime inference for YOLO face detection (no ultralytics dep).

Supports YOLOv8-face / YOLOv11-face ONNX models.

Output format: [1, 5, 8400] = (cx, cy, w, h, conf) × N anchors
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class YOLOBBox:
    """Face bounding box (similar to InsightFace.bbox)."""

    x1: int
    y1: int
    x2: int
    y2: int
    score: float

    @property
    def bbox(self) -> tuple[int, int, int, int]:
        return self.x1, self.y1, self.x2, self.y2

    @property
    def det_score(self) -> float:
        return self.score

    @property
    def kps(self) -> np.ndarray | None:
        return None  # YOLO-face models we use don't output landmarks


def _letterbox(img: np.ndarray, target: int = 640) -> tuple[np.ndarray, float, tuple[int, int]]:
    """Resize image to target×target with padding; return (img, scale, (dw, dh))."""
    h, w = img.shape[:2]
    scale = min(target / w, target / h)
    new_w, new_h = int(w * scale), int(h * scale)
    resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    dw = (target - new_w) // 2
    dh = (target - new_h) // 2

    canvas = np.full((target, target, 3), 114, dtype=np.uint8)
    canvas[dh : dh + new_h, dw : dw + new_w] = resized
    return canvas, scale, (dw, dh)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_thresh: float = 0.45) -> list[int]:
    """Standard non-max suppression. Returns kept indices."""
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = (x2 - x1) * (y2 - y1)
    order = scores.argsort()[::-1]

    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        iw = np.maximum(0, xx2 - xx1)
        ih = np.maximum(0, yy2 - yy1)
        inter = iw * ih
        iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-9)
        order = order[1:][iou <= iou_thresh]
    return keep


class YOLOFaceDetector:
    """ONNX-based YOLO face detector with InsightFace-compatible output."""

    def __init__(
        self,
        model_path: str | Path,
        conf_thresh: float = 0.25,
        iou_thresh: float = 0.45,
        input_size: int = 640,
        providers: list[str] | None = None,
    ) -> None:
        self.model_path = str(model_path)
        self.conf_thresh = conf_thresh
        self.iou_thresh = iou_thresh
        self.input_size = input_size

        import onnxruntime as ort

        providers = providers or ["CUDAExecutionProvider", "CPUExecutionProvider"]
        self.session = ort.InferenceSession(self.model_path, providers=providers)
        self.input_name = self.session.get_inputs()[0].name
        self.active_provider = self.session.get_providers()[0]

    def detect(self, img: np.ndarray) -> list[YOLOBBox]:
        """Run detection on a BGR image. Returns list of YOLOBBox."""
        orig_h, orig_w = img.shape[:2]
        padded, scale, (dw, dh) = _letterbox(img, self.input_size)

        # BGR → RGB, HWC → CHW, normalize 0..1
        x = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        x = x.transpose(2, 0, 1)[None]  # [1, 3, 640, 640]

        # Inference
        out = self.session.run(None, {self.input_name: x})[0]  # [1, 5, 8400]
        preds = out[0].T  # [8400, 5]

        # Filter by confidence
        mask = preds[:, 4] >= self.conf_thresh
        preds = preds[mask]
        if len(preds) == 0:
            return []

        # cx,cy,w,h → x1,y1,x2,y2 (still in 640×640 padded coords)
        cx, cy, w, h = preds[:, 0], preds[:, 1], preds[:, 2], preds[:, 3]
        boxes = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
        scores = preds[:, 4]

        # NMS
        keep = _nms(boxes, scores, self.iou_thresh)
        if not keep:
            return []  # pragma: no cover
        boxes = boxes[keep]
        scores = scores[keep]

        # Undo letterbox: (x_padded - dw) / scale = x_orig
        boxes[:, 0] = (boxes[:, 0] - dw) / scale
        boxes[:, 2] = (boxes[:, 2] - dw) / scale
        boxes[:, 1] = (boxes[:, 1] - dh) / scale
        boxes[:, 3] = (boxes[:, 3] - dh) / scale

        # Clip to image
        boxes[:, 0::2] = np.clip(boxes[:, 0::2], 0, orig_w)
        boxes[:, 1::2] = np.clip(boxes[:, 1::2], 0, orig_h)

        return [
            YOLOBBox(
                x1=int(b[0]),
                y1=int(b[1]),
                x2=int(b[2]),
                y2=int(b[3]),
                score=float(s),
            )
            for b, s in zip(boxes, scores, strict=True)
        ]
