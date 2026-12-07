#!/usr/bin/env bash
# Supervised quick tunnel.
#
# The previous unit was Restart=no, so the tunnel died silently and the only
# symptom was a dead link. This restarts, and because a quick tunnel gets a new
# random hostname every time, it publishes the current URL to a file that
# `url.sh` can read over SSH — otherwise a restart would leave nobody knowing
# where the dashboard moved to.
#
# The auth guard runs on every start, not just the first: systemd restarting
# this must never be a way to expose an unauthenticated dashboard.
set -euo pipefail

LOG="$HOME/dashboard/quick-tunnel.log"
URLFILE="$HOME/dashboard/current-url.txt"
BIN="$HOME/bin/cloudflared"

code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/healthz || echo 000)
if [[ "$code" != "401" ]]; then
  echo "REFUSING: dashboard answered HTTP $code without credentials (expected 401)." >&2
  echo "Set DASH_PASS in ~/dashboard/dashboard.env and restart attendance-dashboard." >&2
  exit 1
fi

: > "$LOG"
rm -f "$URLFILE"

# Publish the hostname as soon as cloudflared prints it.
(
  for _ in $(seq 1 90); do
    u=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" 2>/dev/null | head -1 || true)
    if [[ -n "$u" ]]; then
      printf '%s\n' "$u" > "$URLFILE"
      break
    fi
    sleep 1
  done
) &

exec "$BIN" --no-autoupdate tunnel --url http://127.0.0.1:8080 --logfile "$LOG"
