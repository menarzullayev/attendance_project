"""Unit tests — YOLO face detector: properties, letterbox, NMS, mocked detector."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest


class TestYOLOBBox:
    def test_bbox_property(self) -> None:
        from pipeline.detectors.yolo_face_detector import YOLOBBox

        b = YOLOBBox(10, 20, 100, 200, 0.9)
        assert b.bbox == (10, 20, 100, 200)

    def test_det_score_property(self) -> None:
        from pipeline.detectors.yolo_face_detector import YOLOBBox

        b = YOLOBBox(0, 0, 50, 50, 0.75)
        assert b.det_score == pytest.approx(0.75)

    def test_kps_is_none(self) -> None:
        from pipeline.detectors.yolo_face_detector import YOLOBBox

        b = YOLOBBox(0, 0, 10, 10, 0.5)
        assert b.kps is None


class TestLetterbox:
    def test_wider_image(self) -> None:
        from pipeline.detectors.yolo_face_detector import _letterbox

        img = np.zeros((200, 400, 3), dtype=np.uint8)
        result, scale, (dw, dh) = _letterbox(img, target=640)
        assert result.shape == (640, 640, 3)
        assert dh > 0  # padding added vertically

    def test_taller_image(self) -> None:
        from pipeline.detectors.yolo_face_detector import _letterbox

        img = np.zeros((400, 200, 3), dtype=np.uint8)
        result, scale, (dw, dh) = _letterbox(img, target=640)
        assert result.shape == (640, 640, 3)
        assert dw > 0  # padding added horizontally

    def test_square_image(self) -> None:
        from pipeline.detectors.yolo_face_detector import _letterbox

        img = np.zeros((320, 320, 3), dtype=np.uint8)
        result, scale, (dw, dh) = _letterbox(img, target=640)
        assert result.shape == (640, 640, 3)
        assert dw == 0
        assert dh == 0


class TestNms:
    def test_empty_input_returns_empty(self) -> None:
        from pipeline.detectors.yolo_face_detector import _nms

        assert _nms(np.array([]).reshape(0, 4), np.array([])) == []

    def test_single_box_kept(self) -> None:
        from pipeline.detectors.yolo_face_detector import _nms

        boxes = np.array([[0, 0, 100, 100]], dtype=np.float32)
        scores = np.array([0.9], dtype=np.float32)
        assert _nms(boxes, scores) == [0]

    def test_overlapping_boxes_suppressed(self) -> None:
        from pipeline.detectors.yolo_face_detector import _nms

        boxes = np.array([[0, 0, 100, 100], [10, 10, 110, 110]], dtype=np.float32)
        scores = np.array([0.9, 0.8], dtype=np.float32)
        kept = _nms(boxes, scores)
        assert len(kept) == 1
        assert kept[0] == 0

    def test_non_overlapping_both_kept(self) -> None:
        from pipeline.detectors.yolo_face_detector import _nms

        boxes = np.array([[0, 0, 50, 50], [200, 200, 250, 250]], dtype=np.float32)
        scores = np.array([0.9, 0.8], dtype=np.float32)
        kept = _nms(boxes, scores)
        assert len(kept) == 2


class TestYOLOFaceDetectorMocked:
    def _make_detector(self, conf_thresh: float = 0.25):  # type: ignore[no-untyped-def]
        from pipeline.detectors.yolo_face_detector import YOLOFaceDetector

        mock_input = MagicMock()
        mock_input.name = "images"
        with patch("pipeline.detectors.yolo_face_detector.ort.InferenceSession") as mock_sess:
            mock_sess.return_value.get_inputs.return_value = [mock_input]
            mock_sess.return_value.get_providers.return_value = ["CPUExecutionProvider"]
            d = YOLOFaceDetector("fake.onnx", conf_thresh=conf_thresh)
            d._session_mock = mock_sess.return_value  # stash for test inspection
            return d

    def test_init_attributes(self) -> None:
        from pipeline.detectors.yolo_face_detector import YOLOFaceDetector

        mock_input = MagicMock()
        mock_input.name = "inputs"
        with patch("pipeline.detectors.yolo_face_detector.ort.InferenceSession") as mock_sess:
            mock_sess.return_value.get_inputs.return_value = [mock_input]
            mock_sess.return_value.get_providers.return_value = ["CPUExecutionProvider"]
            d = YOLOFaceDetector("fake.onnx", conf_thresh=0.3, iou_thresh=0.5)
            assert d.conf_thresh == 0.3
            assert d.iou_thresh == 0.5
            assert d.input_name == "inputs"
            assert d.active_provider == "CPUExecutionProvider"

    def test_detect_no_faces_below_threshold(self) -> None:
        from pipeline.detectors.yolo_face_detector import YOLOFaceDetector

        mock_input = MagicMock()
        mock_input.name = "images"
        with patch("pipeline.detectors.yolo_face_detector.ort.InferenceSession") as mock_sess:
            mock_sess.return_value.get_inputs.return_value = [mock_input]
            mock_sess.return_value.get_providers.return_value = ["CPUExecutionProvider"]
            # All confidence scores = 0.0 → below threshold → empty
            mock_sess.return_value.run.return_value = [np.zeros((1, 5, 8400), dtype=np.float32)]
            d = YOLOFaceDetector("fake.onnx", conf_thresh=0.25)
            img = np.zeros((480, 640, 3), dtype=np.uint8)
            result = d.detect(img)
            assert result == []

    def test_detect_one_face(self) -> None:
        from pipeline.detectors.yolo_face_detector import YOLOFaceDetector

        mock_input = MagicMock()
        mock_input.name = "images"
        with patch("pipeline.detectors.yolo_face_detector.ort.InferenceSession") as mock_sess:
            mock_sess.return_value.get_inputs.return_value = [mock_input]
            mock_sess.return_value.get_providers.return_value = ["CPUExecutionProvider"]
            # One detection: cx=320,cy=240,w=100,h=100,conf=0.9 in [1,5,8400] format
            preds = np.zeros((1, 5, 8400), dtype=np.float32)
            preds[0, 0, 0] = 320.0  # cx
            preds[0, 1, 0] = 240.0  # cy
            preds[0, 2, 0] = 100.0  # w
            preds[0, 3, 0] = 100.0  # h
            preds[0, 4, 0] = 0.9  # conf
            mock_sess.return_value.run.return_value = [preds]
            d = YOLOFaceDetector("fake.onnx", conf_thresh=0.5)
            img = np.zeros((480, 640, 3), dtype=np.uint8)
            result = d.detect(img)
            assert len(result) == 1
            assert result[0].score == pytest.approx(0.9, abs=0.01)
