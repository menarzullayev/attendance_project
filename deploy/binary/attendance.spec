# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — Sammu Attendance System (--onefile)
# Build: make binary

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

BACKEND = Path(SPECPATH).parent.parent / "apps" / "backend"

# Bundle heavy runtime dependencies explicitly
_datas: list = [
    (str(BACKEND / "alembic"), "alembic"),
    (str(BACKEND / "alembic.ini"), "."),
]
_binaries: list = []
_hiddenimports: list = [
    "main",
    "config.settings",
    "infrastructure.migrate",
    "workers.camera",
    "workers.ai_worker",
    "workers.sync_worker",
    "workers.enrollment_worker",
    "pipeline.detector_registry",
    "pipeline.recognition_registry",
    "pipeline.face_pipeline",
]

for _pkg in (
    "uvicorn",
    "fastapi",
    "starlette",
    "sqlalchemy",
    "alembic",
    "pydantic",
    "pydantic_settings",
    "aiosqlite",
    "loguru",
    "httpx",
    "numpy",
    "cv2",
    "onnxruntime",
    "insightface",
    "slowapi",
    "jose",
    "cryptography",
    "bcrypt",
    "prometheus_client",
):
    _tmp = collect_all(_pkg)
    _datas += _tmp[0]
    _binaries += _tmp[1]
    _hiddenimports += _tmp[2]

_hiddenimports += collect_submodules("domain")
_hiddenimports += collect_submodules("use_cases")
_hiddenimports += collect_submodules("infrastructure")
_hiddenimports += collect_submodules("presentation")
_hiddenimports += collect_submodules("workers")
_hiddenimports += collect_submodules("pipeline")
_hiddenimports += collect_submodules("adapters")

a = Analysis(
    [str(BACKEND / "run_server.py")],
    pathex=[str(BACKEND), str(BACKEND.parent.parent)],
    binaries=_binaries,
    datas=_datas,
    hiddenimports=_hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter", "matplotlib", "IPython", "jupyter",
        "weasyprint", "gi", "cairo", "pango", "pangocairo",
        "cairocffi", "cssselect2", "tinycss2", "fonttools",
        "testcontainers", "pytest",
    ],
    noarchive=False,
)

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
    upx=True,
    upx_exclude=[],
    console=True,
    onefile=True,
)
