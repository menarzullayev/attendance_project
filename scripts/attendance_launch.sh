#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────
# Attendance — One-click launcher (invoked by the "Attendance" desktop icon).
#
# The operator NEVER opens a terminal: they double-click the Attendance icon,
# the desktop runs this with Terminal=false. It:
#   1. opens the dashboard immediately if the stack is already running
#      (systemd auto-start handles this in production);
#   2. otherwise brings the stack up (systemd, or the dev launcher) and
#      opens the dashboard once it is healthy.
# ─────────────────────────────────────────────────────────────────
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="${SAS_DASHBOARD_URL:-http://localhost:8000/api/v1/docs}"
HEALTH="${SAS_HEALTH_URL:-http://localhost:8000/api/v1/health}"
open_dashboard() { xdg-open "$URL" >/dev/null 2>&1 & }

is_up() { curl -sf --max-time 2 "$HEALTH" >/dev/null 2>&1; }

# 1. Already running → just open the dashboard.
if is_up; then
    open_dashboard
    exit 0
fi

# 2. Bring the stack up via systemd (single service: attendance-api).
if systemctl list-unit-files attendance-api.service >/dev/null 2>&1; then
    pkexec systemctl start attendance-api 2>/dev/null \
        || systemctl start attendance-api 2>/dev/null \
        || true
fi

# 3. Wait for health (~60s) then open the dashboard regardless.
for _ in $(seq 1 60); do
    is_up && break
    sleep 1
done
open_dashboard
