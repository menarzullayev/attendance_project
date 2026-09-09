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


def _link_versioned_so(lib_dir: Path) -> None:
    """Create version-suffixed symlinks (e.g. .so.9.5.1) for cuDNN libs.

    Ubuntu-distributed nvidia-cudnn-cu12 wheels only ship `libcudnn*.so.9`,
    but onnxruntime opens the libraries via their minor-version name (e.g.
    libcudnn_engines_precompiled.so.9.5.1). Mirror that name here.
    """
    if not lib_dir.is_dir():
        return
    for so in lib_dir.glob("libcudnn*.so.9"):
        for suffix in (".5.1", ".5", ""):
            target = so.parent / f"{so.name}{suffix}"
            if target.exists() or target.is_symlink():
                continue
            try:
                target.symlink_to(so.name)
            except OSError:
                pass


if getattr(sys, "frozen", False):
    base = Path(getattr(sys, "_MEIPASS", ""))
    lib_dirs: list[str] = []
    for pattern in ("nvidia/*/lib", "onnxruntime/capi"):
        lib_dirs.extend(str(p) for p in base.glob(pattern) if p.is_dir())
    _prepend_ld_library_path(lib_dirs)

    # cuDNN minor-version symlinks (e.g. libcudnn_*.so.9.5.1 -> libcudnn_*.so.9)
    for d in (base, base / "nvidia" / "cudnn" / "lib"):
        _link_versioned_so(d)
