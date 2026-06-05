#!/usr/bin/env bash
# Sammu Attendance System — systemd installer (single-process edition)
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

# 2. Sync code
echo "▶ Syncing code to $INSTALL_DIR"
rsync -a --delete \
    --exclude=".git" \
    --exclude="__pycache__" \
    --exclude=".venv" \
    --exclude=".env" \
    "$(pwd)/" "$INSTALL_DIR/"
chown -R "$SAS_USER:$SAS_USER" "$INSTALL_DIR"

# 2b. Config file
echo "▶ Checking config: $INSTALL_DIR/.env"
if [ ! -f "$INSTALL_DIR/.env" ]; then
    if [ -f "$INSTALL_DIR/.env.example" ]; then
        cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
        chown "$SAS_USER:$SAS_USER" "$INSTALL_DIR/.env"
    fi
    echo "✗ $INSTALL_DIR/.env yo'q edi — shablondan yaratildi."
    echo "  To'ldiring (DB_PASSWORD, CAMERA_1_SOURCE), so'ng qayta ishga tushiring:"
    echo "    sudo nano $INSTALL_DIR/.env && sudo bash deploy/systemd/install.sh"
    exit 1
fi
if grep -qE '__CHANGE_ME__|USER:PASSWORD@CAMERA_IP' "$INSTALL_DIR/.env"; then
    echo "✗ $INSTALL_DIR/.env hali to'ldirilmagan (placeholder qiymatlar mavjud)."
    echo "  DB_PASSWORD / CAMERA_1_SOURCE ni real qiymatlar bilan almashtiring."
    exit 1
fi
chmod 600 "$INSTALL_DIR/.env"
chown "$SAS_USER:$SAS_USER" "$INSTALL_DIR/.env"
echo "  ✓ Config tayyor (egasi: $SAS_USER, ruxsat: 600)"

# 3. Install dependencies
if ! command -v uv >/dev/null 2>&1 && [ ! -x /usr/local/bin/uv ]; then
    UV_SRC=""
    for cand in "/home/${SUDO_USER:-}/.local/bin/uv" "/root/.local/bin/uv" "$HOME/.local/bin/uv"; do
        [ -n "$cand" ] && [ -x "$cand" ] && UV_SRC="$cand" && break
    done
    if [ -n "$UV_SRC" ]; then
        cp "$UV_SRC" /usr/local/bin/uv && chmod 755 /usr/local/bin/uv
        echo "▶ uv -> /usr/local/bin/uv"
    else
        echo "✗ uv topilmadi. O'rnating: curl -LsSf https://astral.sh/uv/install.sh | sh"
        exit 1
    fi
fi

echo "▶ Installing Python dependencies ($INSTALL_DIR/.venv)"
sudo -u "$SAS_USER" bash -c "cd '$INSTALL_DIR/apps/backend' && uv sync --no-dev"
# GPU runtime (optional — falls back to CPU onnxruntime if not available)
sudo -u "$SAS_USER" bash -c "cd '$INSTALL_DIR/apps/backend' && \
    uv pip install --python '$INSTALL_DIR/apps/backend/.venv/bin/python' \
        onnxruntime-gpu==1.20.1 \
        nvidia-cuda-runtime-cu12==12.4.127 nvidia-cuda-nvrtc-cu12==12.4.127 \
        nvidia-cublas-cu12==12.4.5.8 nvidia-cudnn-cu12==9.1.0.70" || \
    echo "  ⚠ GPU paketlari o'rnatilmadi (CPU rejimida ishlaydi)"

# 4. Database migrations
echo "▶ Running migrations"
sudo -u "$SAS_USER" bash -c "set -a; . '$INSTALL_DIR/.env'; set +a; \
    cd '$INSTALL_DIR/apps/backend' && uv run alembic upgrade head"

# 5. Install systemd unit (single service)
echo "▶ Installing systemd unit"
cp "$INSTALL_DIR/deploy/systemd/sas-api.service" /etc/systemd/system/
systemctl daemon-reload

# 6. Enable & start
systemctl enable sas-api
systemctl restart sas-api

# 7. Verify
sleep 5
echo ""
echo "▶ Service status:"
status=$(systemctl is-active sas-api || true)
echo "  sas-api: $status"

# 8. Smoke test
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
    echo "✓ API health check passed → http://localhost:8000/docs"
else
    echo "⚠ API health check did not pass within 60s — investigate:"
    echo "    journalctl -u sas-api -n 50"
fi

# 9. Desktop launcher
echo "▶ Installing desktop launcher"
chmod +x "$INSTALL_DIR/scripts/sas_launch.sh" 2>/dev/null || true
if [ -f "$INSTALL_DIR/deploy/desktop/sas.desktop.template" ]; then
    mkdir -p /usr/share/applications /usr/share/icons/hicolor/scalable/apps
    sed "s#__INSTALL_DIR__#$INSTALL_DIR#g" \
        "$INSTALL_DIR/deploy/desktop/sas.desktop.template" \
        > /usr/share/applications/sas.desktop
    cp "$INSTALL_DIR/deploy/desktop/sas.svg" \
        /usr/share/icons/hicolor/scalable/apps/sas.svg 2>/dev/null || true
    update-desktop-database /usr/share/applications 2>/dev/null || true
    echo "  ✓ 'SAS — Sammu Attendance' ilovalar menyusiga qo'shildi"
fi

echo ""
echo "✓ O'rnatish tugadi. Faqat bitta service: sas-api"
echo "  - Loglar:  journalctl -fu sas-api"
echo "  - API:     http://localhost:8000/docs"
echo "  - Qayta ishga tushirish: systemctl restart sas-api"
