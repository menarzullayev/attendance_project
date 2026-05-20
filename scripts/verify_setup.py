"""Verify the local development environment is ready.

Run: uv run python scripts/verify_setup.py
"""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from typing import Callable


GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
RED = "\033[0;31m"
RESET = "\033[0m"


def check(name: str, fn: Callable[[], bool], critical: bool = True) -> bool:
    """Run a check and print result. Returns True if OK."""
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
    return os.system(f"{cmd} > /dev/null 2>&1") == 0


def main() -> int:
    print(f"\n{GREEN}▶ Sammu Attendance System — Setup Verification{RESET}\n")
    all_ok = True

    print("Environment:")
    all_ok &= check(".env file exists", lambda: _file_exists(".env"))
    all_ok &= check("config/dev.env", lambda: _file_exists("config/dev.env"))
    all_ok &= check("config/base.env", lambda: _file_exists("config/base.env"))

    print("\nServices:")
    all_ok &= check("PostgreSQL :5432", lambda: _port_open("localhost", 5432))
    all_ok &= check("Redis :6379", lambda: _port_open("localhost", 6379))
    check("MinIO :9000", lambda: _port_open("localhost", 9000), critical=False)
    check("Backend :8000", lambda: _port_open("localhost", 8000), critical=False)
    check("Frontend :3000", lambda: _port_open("localhost", 3000), critical=False)
    check("Mock Yii2 :9999", lambda: _port_open("localhost", 9999), critical=False)
    check("Prometheus :9090", lambda: _port_open("localhost", 9090), critical=False)
    check("Grafana :3001", lambda: _port_open("localhost", 3001), critical=False)

    print("\nTools:")
    all_ok &= check("Python 3.12+", lambda: sys.version_info >= (3, 12))
    all_ok &= check("uv installed", lambda: _command_works("uv --version"))
    check("pnpm installed", lambda: _command_works("pnpm --version"), critical=False)
    check("Docker", lambda: _command_works("docker --version"), critical=False)
    check("Pre-commit", lambda: _command_works("pre-commit --version"), critical=False)

    print("\nProject structure:")
    for path in [
        "apps/backend/main.py",
        "apps/backend/alembic/versions",
        "apps/worker-ai/celery_app.py",
        "apps/worker-sync/celery_app.py",
        "apps/frontend/package.json",
        "apps/admin/manage.py",
        "Makefile",
        "package.json",
        "pyproject.toml",
        "turbo.json",
    ]:
        all_ok &= check(path, lambda p=path: _file_exists(p))

    print("\nDocumentation:")
    for doc in [
        "CLAUDE.md",
        "docs/PRD.md",
        "docs/ARCHITECTURE.md",
        "docs/CONSTITUTION.md",
        "docs/STACK.md",
        "docs/TASK_LIST.md",
        "docs/STATE.md",
    ]:
        all_ok &= check(doc, lambda d=doc: _file_exists(d))

    print()
    if all_ok:
        print(f"{GREEN}✓ Setup verification PASSED{RESET}")
        return 0
    print(f"{RED}✗ Some critical checks failed.{RESET}")
    print("  Run: make services-up && make install && make migrate && make seed")
    return 1


if __name__ == "__main__":
    sys.exit(main())
