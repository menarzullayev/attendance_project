#!/usr/bin/env bash
# Sammu Attendance System — systemd installer
# Run as root on production server: sudo bash deploy/systemd/install.sh

set -euo pipefail

INSTALL_DIR="${INSTALL_DIR:-/opt/sas}"
SAS_USER="${SAS_USER:-sas}"
LOG_DIR="/var/log/sas"
STORAGE_DIR="/var/storage/sas"
LIB_DIR="/var/lib/sas"

echo "▶ Sammu Attendance System — systemd installer"
echo "  Install dir: $INSTALL_DIR"
echo "  Service user: $SAS_USER"

# 1. User & directories
if ! id "$SAS_USER" &>/dev/null; then
    echo "▶ Creating user $SAS_USER"
    useradd --system --shell /bin/bash --create-home --home-dir /home/sas "$SAS_USER"
fi

mkdir -p "$LOG_DIR" "$STORAGE_DIR" "$LIB_DIR" "$INSTALL_DIR"
chown -R "$SAS_USER:$SAS_USER" "$LOG_DIR" "$STORAGE_DIR" "$LIB_DIR" "$INSTALL_DIR"

# 2. Sync code (assumes you run this from repo root)
echo "▶ Syncing code to $INSTALL_DIR"
rsync -a --delete \
    --exclude=".git" \
    --exclude="node_modules" \
    --exclude="__pycache__" \
    --exclude=".venv" \
    --exclude=".env" \
    "$(pwd)/" "$INSTALL_DIR/"

# rsync -a preserves the source (operator) ownership; reclaim everything for
# the service user so it can create its venv and write runtime files.
chown -R "$SAS_USER:$SAS_USER" "$INSTALL_DIR"

# 2b. Config file — secrets live in $INSTALL_DIR/.env (never in git)
echo "▶ Checking config: $INSTALL_DIR/.env"
if [ ! -f "$INSTALL_DIR/.env" ]; then
    if [ -f "$INSTALL_DIR/.env.example" ]; then
        cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
        chown "$SAS_USER:$SAS_USER" "$INSTALL_DIR/.env"
    fi
    echo "✗ $INSTALL_DIR/.env yo'q edi — shablondan yaratildi."
    echo "  To'ldiring (DB_PASSWORD, CAMERA_SOURCE, YII2_API_TOKEN), so'ng qayta ishga tushiring:"
    echo "    sudo nano $INSTALL_DIR/.env && sudo bash deploy/systemd/install.sh"
    exit 1
fi
if grep -qE '__CHANGE_ME__|USER:PASSWORD@CAMERA_IP' "$INSTALL_DIR/.env"; then
    echo "✗ $INSTALL_DIR/.env hali to'ldirilmagan (placeholder qiymatlar mavjud)."
    echo "  DB_PASSWORD / CAMERA_SOURCE / YII2_API_TOKEN ni real qiymatlar bilan almashtiring."
    exit 1
fi
chmod 600 "$INSTALL_DIR/.env"
chown "$SAS_USER:$SAS_USER" "$INSTALL_DIR/.env"
echo "  ✓ Config tayyor (egasi: $SAS_USER, ruxsat: 600)"

# 3. Install dependencies
# Ensure `uv` is on a system PATH so the dedicated $SAS_USER can run it
# (it is usually installed per-user under ~/.local/bin of the human operator).
if ! command -v uv >/dev/null 2>&1 && [ ! -x /usr/local/bin/uv ]; then
    UV_SRC=""
    for cand in "/home/${SUDO_USER:-}/.local/bin/uv" "/root/.local/bin/uv" "$HOME/.local/bin/uv"; do
        [ -n "$cand" ] && [ -x "$cand" ] && UV_SRC="$cand" && break
    done
    if [ -n "$UV_SRC" ]; then
        cp "$UV_SRC" /usr/local/bin/uv && chmod 755 /usr/local/bin/uv
        echo "▶ uv -> /usr/local/bin/uv (system-wide, for $SAS_USER)"
    else
        echo "✗ uv topilmadi. O'rnating: curl -LsSf https://astral.sh/uv/install.sh | sh"
        exit 1
    fi
fi

echo "▶ Installing Python dependencies (single workspace venv at $INSTALL_DIR/.venv)"
cd "$INSTALL_DIR"
# This is a uv workspace (apps/* are members) -> one shared venv at the root.
# --all-packages installs EVERY member's deps (backend + worker-ai cv2/insightface
# + worker-sync), not just the root project.
sudo -u "$SAS_USER" bash -c "cd '$INSTALL_DIR' && uv sync --all-packages --no-dev"
# GPU runtime for the AI worker into the same venv (matches the dev installer).
sudo -u "$SAS_USER" bash -c "uv pip install --python '$INSTALL_DIR/.venv/bin/python' \
    onnxruntime-gpu==1.20.1 \
    nvidia-cuda-runtime-cu12==12.4.127 nvidia-cuda-nvrtc-cu12==12.4.127 \
    nvidia-cublas-cu12==12.4.5.8 nvidia-cudnn-cu12==9.1.0.70" || \
    echo "  ⚠ GPU paketlari o'rnatilmadi (CPU rejimida ishlaydi)"

echo "▶ Installing Node dependencies + build frontend"
sudo -u "$SAS_USER" bash -c "pnpm install --frozen-lockfile"
sudo -u "$SAS_USER" bash -c "pnpm --filter @sas/frontend build"

# 4. Database migrations (load $INSTALL_DIR/.env so alembic uses the same DB as the services)
echo "▶ Running migrations"
sudo -u "$SAS_USER" bash -c "set -a; . '$INSTALL_DIR/.env'; set +a; cd $INSTALL_DIR/apps/backend && uv run alembic upgrade head"

# 5. Install systemd units
echo "▶ Installing systemd units"
cp deploy/systemd/*.service /etc/systemd/system/
systemctl daemon-reload

# 6. Enable & start services
for svc in sas-api sas-worker-ai sas-grabber sas-worker-sync sas-beat sas-frontend; do
    systemctl enable "$svc"
    systemctl restart "$svc"
done

# 7. Verify
sleep 5
echo ""
echo "▶ Service status:"
for svc in sas-api sas-worker-ai sas-grabber sas-worker-sync sas-beat sas-frontend; do
    status=$(systemctl is-active "$svc" || true)
    echo "  $svc: $status"
done

# 8. Smoke test (retry — uvicorn workers + lifespan need a few seconds)
echo ""
API_OK=false
for _ in $(seq 1 30); do
    if curl -sf http://localhost:8000/api/v1/health > /dev/null 2>&1; then
        API_OK=true
        break
    fi
    sleep 2
done
if [ "$API_OK" = true ]; then
    echo "✓ API health check passed"
else
    echo "⚠ API health check did not pass within 60s — investigate later:"
    echo "    journalctl -u sas-api -n 50"
    # Non-fatal: continue so the desktop launcher still installs.
fi

# 9. Desktop launcher — one-click "SAS" icon (no terminal for the operator)
echo "▶ Installing desktop launcher (SAS icon)"
chmod +x "$INSTALL_DIR/scripts/sas_launch.sh" 2>/dev/null || true
if [ -f "$INSTALL_DIR/deploy/desktop/sas.desktop.template" ]; then
    mkdir -p /usr/share/applications /usr/share/icons/hicolor/scalable/apps
    sed "s#__INSTALL_DIR__#$INSTALL_DIR#g" \
        "$INSTALL_DIR/deploy/desktop/sas.desktop.template" \
        > /usr/share/applications/sas.desktop
    cp "$INSTALL_DIR/deploy/desktop/sas.svg" \
        /usr/share/icons/hicolor/scalable/apps/sas.svg 2>/dev/null || true
    update-desktop-database /usr/share/applications 2>/dev/null || true
    echo "  ✓ 'SAS — Sammu Attendance' ilovalar menyusiga qo'shildi (double-click)"
else
    echo "  ⚠ desktop template topilmadi — o'tkazib yuborildi"
fi

echo ""
echo "✓ Installation complete. Next steps:"
echo "  - Configure Nginx: cp deploy/nginx/sas.conf /etc/nginx/conf.d/ && nginx -s reload"
echo "  - Obtain TLS: certbot --nginx -d sas.sammu.uz"
echo "  - Logs: journalctl -fu sas-api"
echo "  - App: 'SAS — Sammu Attendance' ikonkasini bosing (yoki $INSTALL_DIR/scripts/sas_launch.sh)"
