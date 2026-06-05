# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — Sammu Attendance System (--onefile)
# Build: cd apps/backend && pyinstaller ../../deploy/binary/attendance.spec

from pathlib import Path

BACKEND = Path(SPECPATH).parent.parent / "apps" / "backend"

a = Analysis(
    [str(BACKEND / "run_server.py")],
    pathex=[str(BACKEND)],
    binaries=[],
    datas=[
        (str(BACKEND / "alembic"),     "alembic"),
        (str(BACKEND / "alembic.ini"), "."),
    ],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "aiosqlite",
        "sqlite3",
        "sqlalchemy.dialects.sqlite",
        "sqlalchemy.dialects.sqlite.aiosqlite",
        "alembic.runtime.migration",
        "alembic.operations.ops",
        "pydantic.networks",
        "pydantic_settings",
        "jose",
        "jose.jwt",
        "cryptography",
        "casbin",
        "slowapi",
        "loguru",
        "numpy",
        "cv2",
        "insightface",
        "onnxruntime",
        "main",
        "config.settings",
        "domain",
        "use_cases",
        "infrastructure",
        "presentation",
        "workers",
        "pipeline",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter", "matplotlib", "IPython", "jupyter",
        # weasyprint requires GTK/GObject (gi) which PyInstaller can't bundle easily
        "weasyprint", "gi", "cairo", "pango", "pangocairo",
        "cairocffi", "cssselect2", "tinycss2", "fonttools",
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
