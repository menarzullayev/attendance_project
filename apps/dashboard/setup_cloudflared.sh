#!/usr/bin/env bash
# Install cloudflared for the attendance user and stage the tunnel service.
#
# No sudo needed: cloudflared is a single static binary and runs as a
# systemd --user unit alongside the dashboard. Lingering is already enabled for
# this account, so it survives logout and reboot.
#
# The service is installed DISABLED on purpose. Starting a tunnel publishes a
# page that serves staff faces and names, so it must not come up until an
# Access policy is in front of it. See README-cloudflared.md.
set -euo pipefail

BIN_DIR="$HOME/bin"
BIN="$BIN_DIR/cloudflared"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64)  PKG=cloudflared-linux-amd64 ;;
  aarch64) PKG=cloudflared-linux-arm64 ;;
  *) echo "unsupported architecture: $ARCH" >&2; exit 1 ;;
esac

mkdir -p "$BIN_DIR"

if [[ -x "$BIN" ]]; then
  echo "cloudflared already present: $("$BIN" --version 2>&1 | head -1)"
else
  URL="https://github.com/cloudflare/cloudflared/releases/latest/download/$PKG"
  echo "downloading $URL"
  curl -fsSL --retry 3 -o "$BIN.tmp" "$URL"
  chmod +x "$BIN.tmp"
  mv "$BIN.tmp" "$BIN"
  echo "installed: $("$BIN" --version 2>&1 | head -1)"
fi

UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"

ENV_FILE="$HOME/dashboard/cloudflared.env"
if [[ ! -f "$ENV_FILE" ]]; then
  cat > "$ENV_FILE" <<'EOF'
# Paste the token from: Cloudflare Zero Trust → Networks → Tunnels → your tunnel
# → Install and run a connector. Keep this file at mode 600 — the token alone
# is enough to publish the dashboard.
TUNNEL_TOKEN=
EOF
  chmod 600 "$ENV_FILE"
  echo "created $ENV_FILE (empty token — fill it in)"
fi

cat > "$UNIT_DIR/cloudflared-dashboard.service" <<EOF
[Unit]
Description=Cloudflare Tunnel for the attendance accuracy dashboard
After=network-online.target attendance-dashboard.service
Wants=network-online.target

[Service]
Type=simple
EnvironmentFile=$ENV_FILE
ExecStart=$BIN --no-autoupdate tunnel run
Restart=always
RestartSec=10
TimeoutStopSec=15

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
echo
echo "staged (not started): cloudflared-dashboard.service"
echo "next: fill TUNNEL_TOKEN in $ENV_FILE, add an Access policy, then"
echo "      systemctl --user enable --now cloudflared-dashboard"
