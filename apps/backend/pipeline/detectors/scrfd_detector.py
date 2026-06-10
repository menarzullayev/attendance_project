"""SCRFD ONNX inference (standalone, no insightface dependency).

Supports SCRFD-{500M, 1G, 2.5G, 10G, 34G} models — with or without keypoints (_kps).

Output: bbox + 5 keypoints + confidence, compatible with InsightFace Face object.

Reference: https://github.com/deepinsight/insightface/blob/master/detection/scrfd/
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort


@dataclass(frozen=True)
class SCRFDFace:
    """Detected face — interface-compatible with InsightFace Face."""

    bbox_arr: np.ndarray  # shape (4,): [x1, y1, x2, y2]
    score: float
    landmarks: np.ndarray  # shape (5, 2)

    @property
    def bbox(self) -> np.ndarray:
        return self.bbox_arr

    @property
    def det_score(self) -> float:
        return self.score

    @property
    def kps(self) -> np.ndarray:
        return self.landmarks


def _distance2bbox(points: np.ndarray, distance: np.ndarray) -> np.ndarray:
    """Decode distance prediction to bbox (x1, y1, x2, y2)."""
    x1 = points[:, 0] - distance[:, 0]
    y1 = points[:, 1] - distance[:, 1]
    x2 = points[:, 0] + distance[:, 2]
    y2 = points[:, 1] + distance[:, 3]
    return np.stack([x1, y1, x2, y2], axis=-1)


def _distance2kps(points: np.ndarray, distance: np.ndarray) -> np.ndarray:
    """Decode 5 keypoints (10 values = 5×(x,y))."""
    preds = []
    for i in range(0, distance.shape[1], 2):
        px = points[:, 0] + distance[:, i]
        py = points[:, 1] + distance[:, i + 1]
        preds.append(px)
        preds.append(py)
    return np.stack(preds, axis=-1)


def _nms(dets: np.ndarray, iou_thresh: float = 0.4) -> list[int]:
    """Standard NMS on [x1,y1,x2,y2,score] format."""
    x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = scores.argsort()[::-1]

    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1)
        h = np.maximum(0.0, yy2 - yy1 + 1)
        inter = w * h
        iou = inter / (areas[i] + areas[order[1:]] - inter)
        order = order[1:][iou <= iou_thresh]
    return keep


class SCRFDDetector:
    """ONNX-based SCRFD face detector."""

    def __init__(
        self,
        model_path: str | Path,
        conf_thresh: float = 0.5,
        nms_thresh: float = 0.4,
        input_size: int = 640,
        providers: list[str] | None = None,
    ) -> None:
        self.model_path = str(model_path)
        self.conf_thresh = conf_thresh
        self.nms_thresh = nms_thresh
        self.input_size = input_size

        providers = providers or ["CUDAExecutionProvider", "CPUExecutionProvider"]
        self.session = ort.InferenceSession(self.model_path, providers=providers)
        self.input_name = self.session.get_inputs()[0].name
        self.output_names = [o.name for o in self.session.get_outputs()]
        self.active_provider = self.session.get_providers()[0]

        # SCRFD config (default for 640x640 input)
        # 3 strides, 2 anchors per cell
        self.feat_stride_fpn = [8, 16, 32]
        self.num_anchors = 2

        # Has keypoints? Check output count
        self.use_kps = any("kps" in o for o in self.output_names)

        self._anchor_cache: dict[tuple[int, int], np.ndarray] = {}

    def _get_anchors(self, height: int, width: int, stride: int) -> np.ndarray:
        """Generate anchor centers for given feature map size."""
        key = (height, width, stride)
        if key in self._anchor_cache:
            return self._anchor_cache[key]

        anchor_centers = np.stack(
            np.mgrid[:height, :width][::-1], axis=-1
        ).astype(np.float32)
        anchor_centers = (anchor_centers * stride).reshape((-1, 2))
        if self.num_anchors > 1:
            anchor_centers = np.stack(
                [anchor_centers] * self.num_anchors, axis=1
            ).reshape((-1, 2))

        self._anchor_cache[key] = anchor_centers
        return anchor_centers

    def detect(self, img: np.ndarray) -> list[SCRFDFace]:
        """Run face detection on a BGR image."""
        orig_h, orig_w = img.shape[:2]

        # Letterbox preprocessing
        scale = min(self.input_size / orig_w, self.input_size / orig_h)
        new_w, new_h = int(orig_w * scale), int(orig_h * scale)
        resized = cv2.resize(img, (new_w, new_h))

        canvas = np.zeros((self.input_size, self.input_size, 3), dtype=np.uint8)
        canvas[:new_h, :new_w] = resized

        # Normalize: BGR → RGB, [0..255] → [-1..1] (SCRFD style)
        blob = cv2.dnn.blobFromImage(
            canvas,
            scalefactor=1.0 / 128,
            size=(self.input_size, self.input_size),
            mean=(127.5, 127.5, 127.5),
            swapRB=True,
        )

        # Inference
        outputs = self.session.run(self.output_names, {self.input_name: blob})
        outputs_dict = dict(zip(self.output_names, outputs, strict=True))

        # Decode each FPN level
        all_scores: list[np.ndarray] = []
        all_bboxes: list[np.ndarray] = []
        all_kpss: list[np.ndarray] = []

        for stride in self.feat_stride_fpn:
            scores = outputs_dict[f"score_{stride}"]  # [N, 1]
            bbox_preds = outputs_dict[f"bbox_{stride}"] * stride  # [N, 4]
            kps_preds = outputs_dict.get(f"kps_{stride}")
            if kps_preds is not None:
                kps_preds = kps_preds * stride  # [N, 10]

            # Feature map size
            feat_h = self.input_size // stride
            feat_w = self.input_size // stride
            anchor_centers = self._get_anchors(feat_h, feat_w, stride)

            # Filter by confidence
            pos = np.where(scores >= self.conf_thresh)[0]
            if len(pos) == 0:
                continue

            pos_scores = scores[pos]
            pos_bboxes = _distance2bbox(anchor_centers[pos], bbox_preds[pos])
            all_scores.append(pos_scores)
            all_bboxes.append(pos_bboxes)

            if kps_preds is not None:
                pos_kps = _distance2kps(anchor_centers[pos], kps_preds[pos])
                all_kpss.append(pos_kps)

        if not all_bboxes:
            return []

        bboxes = np.vstack(all_bboxes)
        scores = np.vstack(all_scores).ravel()
        kpss = np.vstack(all_kpss) if all_kpss else None

        # Combine for NMS
        dets = np.hstack([bboxes, scores[:, None]])
        keep = _nms(dets, self.nms_thresh)
        if not keep:
            return []  # pragma: no cover

        bboxes = bboxes[keep]
        scores = scores[keep]
        if kpss is not None:
            kpss = kpss[keep].reshape(-1, 5, 2)

        # Undo letterbox scaling
        bboxes /= scale
        if kpss is not None:
            kpss /= scale

        # Clip to image
        bboxes[:, 0::2] = np.clip(bboxes[:, 0::2], 0, orig_w)
        bboxes[:, 1::2] = np.clip(bboxes[:, 1::2], 0, orig_h)

        return [
            SCRFDFace(
                bbox_arr=bboxes[i],
                score=float(scores[i]),
                landmarks=kpss[i] if kpss is not None else np.zeros((5, 2)),
            )
            for i in range(len(bboxes))
        ]
