"""PyInstaller entry point — wraps uvicorn.run() for binary packaging."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _frozen_install_root() -> Path:
    return Path(sys.executable).resolve().parent.parent.parent


def _setup_paths() -> None:
    """Ensure ATTENDANCE_HOME/cwd and sys.path for frozen and dev runs."""
    if getattr(sys, "frozen", False):
        default_home = _frozen_install_root()
        home = Path(os.environ.get("ATTENDANCE_HOME", default_home)).resolve()
        os.environ["ATTENDANCE_HOME"] = str(home)
        os.chdir(home)
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass and meipass not in sys.path:
            sys.path.insert(0, meipass)
    else:
        backend = Path(__file__).resolve().parent
        root = backend.parent.parent
        os.environ.setdefault("ATTENDANCE_HOME", str(root))
        if str(backend) not in sys.path:
            sys.path.insert(0, str(backend))


_setup_paths()

# Eager imports — PyInstaller must see the full dependency tree at analysis time
import uvicorn  # noqa: E402
from main import app  # noqa: E402

if __name__ == "__main__":
    host = os.getenv("BIND_HOST", "0.0.0.0")
    port = int(os.getenv("BIND_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, workers=1, log_level="info")
