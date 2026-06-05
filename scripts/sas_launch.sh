#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────
# SAS — One-click launcher (invoked by the "SAS" desktop icon).
#
# The operator NEVER opens a terminal: they double-click the SAS icon,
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
SERVICES="sas-api sas-worker-ai sas-worker-sync sas-beat sas-grabber"

open_dashboard() { xdg-open "$URL" >/dev/null 2>&1 & }

is_up() { curl -sf --max-time 2 "$HEALTH" >/dev/null 2>&1; }

# 1. Already running → just open the dashboard.
if is_up; then
    open_dashboard
    exit 0
fi

# 2. Bring the stack up. Prefer systemd (production); fall back to dev launcher.
# shellcheck disable=SC2086
if systemctl list-unit-files sas-api.service >/dev/null 2>&1; then
    # System units need privilege; pkexec shows a GUI prompt (no terminal).
    pkexec systemctl start $SERVICES 2>/dev/null \
        || systemctl start $SERVICES 2>/dev/null \
        || true
elif [ -x "$ROOT/scripts/sas_start.sh" ]; then
    nohup bash "$ROOT/scripts/sas_start.sh" --headless >/tmp/sas-launch.log 2>&1 &
fi

# 3. Wait for health (~60s) then open the dashboard regardless.
for _ in $(seq 1 60); do
    is_up && break
    sleep 1
done
open_dashboard
