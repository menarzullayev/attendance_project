# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — Sammu Attendance System (--onefile, GPU)
# Build: make binary
#
# Design: minimal production bundle — no test modules, no dead auth deps,
# no matplotlib/GUI, no onnxruntime.tools/transformers bloat.

from pathlib import Path
import os

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).parent.parent
BACKEND = ROOT / "apps" / "backend"
VENV_SITE = ROOT / ".venv" / "lib" / "python3.12" / "site-packages"
_datas: list = [
    (str(BACKEND / "alembic"), "alembic"),
    (str(BACKEND / "alembic.ini"), "."),
]
_binaries: list = []
_hiddenimports: list = [
    "runner",
    "config.settings",
    "infrastructure.migrate",
    "infrastructure.yii2.visit_sync",
    "workers.camera",
    "workers.ai_worker",
    "workers.enrollment_worker",
    "pipeline.detector_registry",
    "pipeline.detectors.yolo_face_detector",
    "pipeline.detectors.scrfd_detector",
    "pipeline.recognition_registry",
    "pipeline.face_pipeline",
    "numpy.testing",  # scipy imports this at runtime — must not exclude
    "skimage.transform",
    "skimage.transform._geometric",
    "onnxruntime",
    # stdlib modules used by alembic/env.py via dynamic load — PyInstaller
    # cannot see them through alembic's importlib path.
    "logging.config",
    "logging.handlers",
]

# Exclude test/dev/heavy optional subtrees from submodule collection.
def _prod_filter(name: str) -> bool:
    blocked = (
        ".tests", ".test_", "._pytest",
        "alembic.testing",
        "numpy.tests",  # not numpy.testing — scipy needs it at runtime
        "aiosqlite.tests",
        "onnxruntime.tools", "onnxruntime.transformers",
        "onnxruntime.quantization",
        # optional deps: don't try to import/include them during analysis
        "twisted",
        "torch",
        "pysqlite2",
        "MySQLdb",
        "cdflib",
        "matplotlib",
    )
    return not any(b in name for b in blocked)


# Lean submodule collection (no collect_all — avoids numpy.tests etc.)
for _pkg in (
    "sqlalchemy",
    "alembic",
    "pydantic",
    "pydantic_settings",
    "aiosqlite",
    "loguru",
    "httpx",
):
    _hiddenimports += collect_submodules(_pkg, filter=_prod_filter)

# App packages (production code only)
for _pkg in ("domain", "infrastructure", "workers", "pipeline", "adapters"):
    _hiddenimports += collect_submodules(_pkg, filter=_prod_filter)

# scipy + skimage — insightface face_align / albumentations chain
_hiddenimports += collect_submodules("scipy", filter=_prod_filter)
_hiddenimports += collect_submodules("skimage", filter=_prod_filter)
_binaries += collect_dynamic_libs("scipy")

# CV / AI — binaries + data required at runtime
for _pkg in ("cv2", "insightface"):
    _tmp = collect_all(_pkg)
    _datas += _tmp[0]
    _binaries += _tmp[1]
    _hiddenimports += [h for h in _tmp[2] if _prod_filter(h)]

# ONNX Runtime — libs + capi only (not tools/transformers)
_onnxrt_dyn = collect_dynamic_libs("onnxruntime")
_binaries += [b for b in _onnxrt_dyn if "tensorrt" not in b[0].lower()]
_datas += [d for d in collect_data_files("onnxruntime") if "tensorrt" not in d[0].lower()]

# NVIDIA CUDA wheels (onnxruntime-gpu runtime).
# Use pyinstaller-hooks-contrib's per-package hooks — they handle versioned
# symbol layout correctly. Manual glob (old approach) mixed libs from
# different cuDNN versions and broke runtime symbol lookups.
for _nvpkg in (
    "nvidia.cudnn",
    "nvidia.cublas",
    "nvidia.cuda_runtime",
    "nvidia.cuda_nvrtc",
    "nvidia.cufft",
    "nvidia.curand",
    "nvidia.cusparse",
    "nvidia.nvjitlink",
):
    _binaries += collect_dynamic_libs(_nvpkg)

_excludes = [
    # GUI / notebooks (matplotlib NOT excluded — insightface/skimage need it at
    # import time; the actual rendering pipeline never calls it.)
    "tkinter", "IPython", "jupyter", "PyQt5", "PyQt6", "wx", "gtk",
    # Removed in Phase 1 dead-code cleanup
    "jose", "jwt", "cryptography", "bcrypt", "casbin", "passlib", "weasyprint",
    "gi", "cairo", "pango", "pangocairo", "cairocffi", "cssselect2", "tinycss2",
    # Test frameworks
    "pytest", "testcontainers", "_pytest",
    # keep unittest — numpy.testing imports it at runtime via scipy
    "numpy.tests",  # keep numpy.testing — scipy runtime dependency
    "alembic.testing",
    "aiosqlite.tests",
    "skimage.tests",
    # skimage submodules that pull matplotlib transitively (we only need
    # skimage.transform for face alignment + skimage.io because insightface's
    # face3d.mesh.io imports it during package init).
    "skimage.filters",
    "skimage.viewer",
    "skimage.future",
    # InsightFace 3D mesh visualization — only the `vis` submodule imports
    # matplotlib. Keep the rest of face3d because insightface.__init__ chain
    # imports `face3d.mesh.cython.mesh_core_cython` at startup.
    "insightface.thirdparty.face3d.mesh.vis",
    "insightface.thirdparty.face3d.mesh_numpy.vis",
    # scipy optional backend that PyInstaller can't satisfy without `dask`
    "scipy._lib.array_api_compat.dask",
    # ONNX optional heavy modules
    "onnxruntime.tools",
    "onnxruntime.transformers",
    "onnxruntime.quantization",
    # Optional DB drivers (only used if explicitly configured)
    "pysqlite2",
    "MySQLdb",
    # Optional scipy atom (often referenced by optional scipy bits)
    "scipy.special._cdflib",
    # TensorRT provider (if TRT libs missing, PyInstaller shows noisy dependency warnings)
    "tensorrt",
    "libonnxruntime_providers_tensorrt.so",
    # TensorFlow hooks (not used)
    "tensorflow", "tensorboard",
]

a = Analysis(
    [str(BACKEND / "run_server.py")],
    pathex=[str(BACKEND), str(ROOT)],
    binaries=_binaries,
    datas=_datas,
    hiddenimports=_hiddenimports,
    hookspath=[],
    runtime_hooks=[str(Path(SPECPATH) / "rthook_cuda.py")],
    excludes=_excludes,
    noarchive=False,
)

# Strip system libs that PyInstaller bundles by default. Bundled libstdc++ /
# libgcc_s / libgomp from PyInstaller's Python build are typically OLDER than
# what cuDNN needs and cause CUDNN_STATUS_SUBLIBRARY_LOADING_FAILED at runtime.
# Let the OS loader resolve these from system /lib/x86_64-linux-gnu/.
_SYSTEM_LIBS = {"libstdc++.so.6", "libgcc_s.so.1", "libgomp.so.1"}
a.binaries = [b for b in a.binaries if Path(b[0]).name not in _SYSTEM_LIBS]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="attendance-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=os.getenv("PYINSTALLER_UPX", "1") == "1",
    upx_exclude=[],
    console=True,
    onefile=os.getenv("PYINSTALLER_ONEFILE", "1") == "1",
)
