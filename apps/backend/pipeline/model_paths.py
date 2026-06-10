"""Bundled AI model paths for university delivery (ATTENDANCE_HOME/models/)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def attendance_home() -> Path:
    if home := os.environ.get("ATTENDANCE_HOME"):
        return Path(home).resolve()
    if getattr(sys, "frozen", False):  # pragma: no cover
        return Path.cwd().resolve()  # pragma: no cover
    return Path(__file__).resolve().parents[3]


def detection_models_dir() -> Path:
    """YOLO/SCRFD ONNX files — bundled models/detection/ or ~/.cache/sas_models."""
    if env := os.environ.get("MODELS_DETECTION_DIR"):
        return Path(env).resolve()
    bundled = attendance_home() / "models" / "detection"
    if bundled.is_dir() and any(bundled.glob("*.onnx")):
        return bundled
    return Path.home() / ".cache" / "sas_models"


def insightface_models_dir() -> Path:
    """ArcFace + landmark bundles — models/insightface/ or ~/.insightface/models."""
    if env := os.environ.get("MODELS_INSIGHTFACE_DIR"):
        return Path(env).resolve()
    bundled = attendance_home() / "models" / "insightface"
    if bundled.is_dir() and any(bundled.rglob("*.onnx")):
        return bundled
    return Path.home() / ".insightface" / "models"
