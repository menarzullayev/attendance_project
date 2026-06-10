"""PyInstaller entry point — wraps uvicorn.run() for binary packaging."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _frozen_install_root() -> Path:  # pragma: no cover
    return Path(sys.executable).resolve().parent.parent.parent  # pragma: no cover


def _setup_paths() -> None:
    """Ensure ATTENDANCE_HOME/cwd and sys.path for frozen and dev runs."""
    if getattr(sys, "frozen", False):  # pragma: no cover
        default_home = _frozen_install_root()  # pragma: no cover
        home = Path(os.environ.get("ATTENDANCE_HOME", default_home)).resolve()  # pragma: no cover
        os.environ["ATTENDANCE_HOME"] = str(home)  # pragma: no cover
        os.chdir(home)  # pragma: no cover
        meipass = getattr(sys, "_MEIPASS", "")  # pragma: no cover
        if meipass and meipass not in sys.path:  # pragma: no cover
            sys.path.insert(0, meipass)  # pragma: no cover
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

if __name__ == "__main__":  # pragma: no cover
    host = os.getenv("BIND_HOST", "0.0.0.0")  # pragma: no cover  # nosec B104  # noqa: S104
    port = int(os.getenv("BIND_PORT", "8000"))  # pragma: no cover
    uvicorn.run(app, host=host, port=port, workers=1, log_level="info")  # pragma: no cover
