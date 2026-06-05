"""PyInstaller entry point — wraps uvicorn.run() for binary packaging."""
from __future__ import annotations

import os
import sys


def _setup_paths() -> None:
    if getattr(sys, "frozen", False):
        # Running as compiled binary — set working dir to binary location
        base = os.path.dirname(sys.executable)
        os.chdir(base)
        # Alembic versions dir needs to be in the module search path
        if base not in sys.path:
            sys.path.insert(0, base)


if __name__ == "__main__":
    _setup_paths()

    import uvicorn
    from main import app  # noqa: PLC0415

    host = os.getenv("BIND_HOST", "127.0.0.1")
    port = int(os.getenv("BIND_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, workers=1, log_level="info")
