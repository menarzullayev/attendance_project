"""Verify the local development environment is ready.

Run: uv run python scripts/verify_setup.py
"""

from __future__ import annotations

import os
import socket
import sys
from collections.abc import Callable
from pathlib import Path

GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
RED = "\033[0;31m"
RESET = "\033[0m"


def check(name: str, fn: Callable[[], bool], critical: bool = True) -> bool:
    try:
        ok = fn()
    except Exception as exc:
        ok = False
        error = str(exc)
    else:
        error = ""

    if ok:
        print(f"  {GREEN}✓{RESET} {name}")
        return True
    symbol = f"{RED}✗{RESET}" if critical else f"{YELLOW}⚠{RESET}"
    print(f"  {symbol} {name}{' — ' + error if error else ''}")
    return not critical


def _port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _file_exists(path: str) -> bool:
    return Path(path).exists()


def _command_works(cmd: str) -> bool:
    return os.system(f"{cmd} > /dev/null 2>&1") == 0  # noqa: S605


def main() -> int:
    print(f"\n{GREEN}▶ Sammu Attendance System — Setup Verification{RESET}\n")
    all_ok = True

    print("Environment:")
    all_ok &= check(
        "env files (in/out or .env)",
        lambda: _file_exists("in.env") or _file_exists("out.env") or _file_exists(".env"),
    )
    # config/ dagi alohida env fayllari ixtiyoriy; root in.env/out.env yetarli.

    print("\nServices (optional unless noted):")
    check("Redis :6379", lambda: _port_open("localhost", 6379), critical=False)
    check("Backend :8000", lambda: _port_open("localhost", 8000), critical=False)
    check("Mock Yii2 :9999", lambda: _port_open("localhost", 9999), critical=False)

    print("\nTools:")
    all_ok &= check("Python 3.12+", lambda: sys.version_info >= (3, 12))
    all_ok &= check("uv installed", lambda: _command_works("uv --version"))
    check("Pre-commit", lambda: _command_works("pre-commit --version"), critical=False)

    print("\nProject structure (monolith):")
    for path in [
        "apps/backend/main.py",
        "apps/backend/run_server.py",
        "apps/backend/alembic/versions",
        "attendance",
        "Makefile",
        "pyproject.toml",
        "data/attendance.db",
    ]:
        exists = _file_exists(path)
        if path == "data/attendance.db":
            check(path, lambda e=exists: e, critical=False)
        else:
            all_ok &= check(path, lambda e=exists: e)

    print("\nDocumentation:")
    for doc in [
        "CLAUDE.md",
        "docs/PRD.md",
        "docs/ARCHITECTURE.md",
        "docs/LOCAL_GUIDE.md",
        "README-DELIVERY.md",
    ]:
        all_ok &= check(doc, lambda d=doc: _file_exists(d))

    print()
    if all_ok:
        print(f"{GREEN}✓ Setup OK — ready for local development{RESET}\n")
        return 0
    print(f"{RED}✗ Some critical checks failed{RESET}\n")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
