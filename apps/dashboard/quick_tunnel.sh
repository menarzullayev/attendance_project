#!/usr/bin/env bash
# Bring up a temporary Cloudflare quick tunnel in front of the dashboard.
#
# A quick tunnel URL is public to anyone who learns it, so this refuses to run
# unless the dashboard actually demands a password first. That check is the
# whole point — without it this script would publish 1908 people's face photos.
set -euo pipefail

ENV_FILE="$HOME/dashboard/dashboard.env"
LOG="$HOME/dashboard/quick-tunnel.log"
BIN="$HOME/bin/cloudflared"

[[ -x "$BIN" ]] || { echo "cloudflared missing — run setup_cloudflared.sh" >&2; exit 1; }

# Refuse to expose an unauthenticated dashboard.
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/healthz)
if [[ "$code" != "401" ]]; then
  echo "REFUSING: dashboard answered HTTP $code without credentials (expected 401)." >&2
  echo "Set DASH_PASS in $ENV_FILE and restart attendance-dashboard first." >&2
  exit 1
fi
echo "auth check: dashboard returns 401 without credentials — good"

systemctl --user stop cloudflared-quick 2>/dev/null || true
: > "$LOG"

cat > "$HOME/.config/systemd/user/cloudflared-quick.service" <<EOF
[Unit]
Description=Temporary Cloudflare quick tunnel for the review dashboard
After=network-online.target attendance-dashboard.service
Wants=network-online.target

[Service]
Type=simple
ExecStart=$BIN --no-autoupdate tunnel --url http://127.0.0.1:8080 --logfile $LOG
Restart=no

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user start cloudflared-quick

echo "waiting for the public URL..."
for _ in $(seq 1 40); do
  url=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" 2>/dev/null | head -1 || true)
  [[ -n "$url" ]] && break
  sleep 1
done

if [[ -z "${url:-}" ]]; then
  echo "no URL yet — check $LOG" >&2
  tail -20 "$LOG" >&2
  exit 1
fi

echo
echo "PUBLIC URL: $url"
echo "stop with:  systemctl --user stop cloudflared-quick"
