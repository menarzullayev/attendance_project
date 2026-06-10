"""PyInstaller runtime hook — expose bundled NVIDIA CUDA libs to onnxruntime-gpu."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _prepend_ld_library_path(paths: list[str]) -> None:
    existing = os.environ.get("LD_LIBRARY_PATH", "")
    merged = ":".join(p for p in paths if p)
    if existing:
        merged = f"{merged}:{existing}" if merged else existing
    if merged:
        os.environ["LD_LIBRARY_PATH"] = merged


if getattr(sys, "frozen", False):
    base = Path(getattr(sys, "_MEIPASS", ""))
    lib_dirs: list[str] = []
    for pattern in ("nvidia/*/lib", "onnxruntime/capi"):
        lib_dirs.extend(str(p) for p in base.glob(pattern) if p.is_dir())
    _prepend_ld_library_path(lib_dirs)
