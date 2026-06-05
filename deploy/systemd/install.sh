#!/usr/bin/env bash
# Sammu Attendance System — universitetga o'rnatish skripti
# Ishlatish: sudo bash deploy/systemd/install.sh

set -euo pipefail

INSTALL_DIR="/opt/attendance"
APP_USER="attendance"
LOG_DIR="/var/log/attendance"
STORAGE_DIR="/var/storage/attendance"
DATA_DIR="$INSTALL_DIR/data"
VENV="$INSTALL_DIR/apps/backend/.venv"
PORT=8080

# ─── ranglar ───────────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}✓${NC} $*"; }
warn() { echo -e "${YELLOW}⚠${NC} $*"; }
err()  { echo -e "${RED}✗${NC} $*"; exit 1; }

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Sammu Attendance System — O'rnatish"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

[ "$EUID" -ne 0 ] && err "sudo bilan ishga tushiring: sudo bash $0"

# ─── 1. Foydalanuvchi va papkalar ──────────────────────────────────────────────
echo ""
echo "▶ 1/7  Foydalanuvchi va papkalar..."
if ! id "$APP_USER" &>/dev/null; then
    useradd --system --shell /bin/bash --create-home --home-dir /home/attendance "$APP_USER"
    ok "Foydalanuvchi '$APP_USER' yaratildi"
else
    ok "Foydalanuvchi '$APP_USER' mavjud"
fi

mkdir -p "$LOG_DIR" "$STORAGE_DIR" "$DATA_DIR" "$INSTALL_DIR"

# ─── 2. Kod ko'chirish ─────────────────────────────────────────────────────────
echo ""
echo "▶ 2/7  Kod ko'chirilmoqda..."
rsync -a --delete \
    --exclude=".git" \
    --exclude="__pycache__" \
    --exclude="*.pyc" \
    --exclude=".venv" \
    --exclude="data/" \
    --exclude="apps/backend/data/" \
    "$(cd "$(dirname "$0")/../.." && pwd)/" "$INSTALL_DIR/"
chown -R "$APP_USER:$APP_USER" "$INSTALL_DIR" "$LOG_DIR" "$STORAGE_DIR"
ok "Kod $INSTALL_DIR ga ko'chirildi"

# ─── 3. Config tekshirish ──────────────────────────────────────────────────────
echo ""
echo "▶ 3/7  Config tekshirilmoqda..."
CONFIG_FILE="$INSTALL_DIR/config/prod.env"
if [ ! -f "$CONFIG_FILE" ]; then
    err "Config topilmadi: $CONFIG_FILE\n  Avval to'ldiring: config/prod.env"
fi

# Muhim qiymatlar bo'sh emasligini tekshir
RTSP=$(grep -E "^CAMERA_1_SOURCE=" "$CONFIG_FILE" | cut -d= -f2- | tr -d '"')
if [ -z "$RTSP" ] || echo "$RTSP" | grep -qE "CHANGE_ME|example|10\.0\.0\."; then
    warn "CAMERA_1_SOURCE hali to'ldirilmagan ($CONFIG_FILE)"
    warn "O'rnatishdan keyin to'ldiring va: systemctl restart attendance-api"
fi
chmod 600 "$CONFIG_FILE"
chown "$APP_USER:$APP_USER" "$CONFIG_FILE"
ok "Config tayyor"

# ─── 4. uv tekshirish / o'rnatish ─────────────────────────────────────────────
echo ""
echo "▶ 4/7  Python muhiti..."
UV_BIN=""
for p in /usr/local/bin/uv /usr/bin/uv "$HOME/.local/bin/uv" "/home/${SUDO_USER:-}/.local/bin/uv"; do
    [ -x "$p" ] && UV_BIN="$p" && break
done
if [ -z "$UV_BIN" ]; then
    echo "  uv o'rnatilmoqda..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    UV_BIN="$HOME/.local/bin/uv"
fi
# Global joyga ko'chir
[ "$UV_BIN" != "/usr/local/bin/uv" ] && cp "$UV_BIN" /usr/local/bin/uv && chmod 755 /usr/local/bin/uv
UV_BIN=/usr/local/bin/uv
ok "uv tayyor: $(uv --version)"

echo "  Python paketlari o'rnatilmoqda (bu 2-3 daqiqa olishi mumkin)..."
sudo -u "$APP_USER" bash -c "cd '$INSTALL_DIR/apps/backend' && '$UV_BIN' sync --no-dev 2>&1" | \
    grep -v "^Resolved\|^Audited" || true

# GPU kutubxonalari
echo "  GPU (CUDA) kutubxonalari o'rnatilmoqda..."
GPU_OK=false
sudo -u "$APP_USER" bash -c "
    cd '$INSTALL_DIR/apps/backend'
    '$UV_BIN' pip install \
        onnxruntime-gpu==1.20.1 \
        nvidia-cublas-cu12 \
        nvidia-cuda-runtime-cu12 \
        nvidia-cuda-nvrtc-cu12 \
        nvidia-cufft-cu12 \
        nvidia-curand-cu12 \
        nvidia-cudnn-cu12 \
        2>&1 | tail -3
" && GPU_OK=true

if $GPU_OK; then
    ok "GPU (CUDA) kutubxonalari o'rnatildi"
else
    warn "GPU o'rnatilmadi — CPU rejimida ishlaydi (inference sekinroq bo'ladi)"
fi

# ─── 5. Ma'lumotlar bazasi ─────────────────────────────────────────────────────
echo ""
echo "▶ 5/7  Ma'lumotlar bazasi migratsiyasi..."
sudo -u "$APP_USER" bash -c "
    set -a
    [ -f '$CONFIG_FILE' ] && source '$CONFIG_FILE'
    set +a
    export ENVIRONMENT=production
    export PYTHONPATH='$INSTALL_DIR'
    mkdir -p '$INSTALL_DIR/data' '$INSTALL_DIR/apps/backend/data'
    cd '$INSTALL_DIR'
    '$VENV/bin/python' -m alembic -c apps/backend/alembic.ini upgrade head 2>&1
" || warn "Migratsiya muammo — logni tekshiring: journalctl -u attendance-api"
ok "Ma'lumotlar bazasi tayyor"

# ─── 6. Systemd service ────────────────────────────────────────────────────────
echo ""
echo "▶ 6/7  Systemd service o'rnatilmoqda..."
cp "$INSTALL_DIR/deploy/systemd/attendance-api.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable attendance-api
systemctl restart attendance-api
ok "attendance-api service ishga tushdi"

# ─── 7. Tekshirish ─────────────────────────────────────────────────────────────
echo ""
echo "▶ 7/7  Tekshirilmoqda..."
sleep 6

STATUS=$(systemctl is-active attendance-api 2>/dev/null || echo "failed")
if [ "$STATUS" = "active" ]; then
    ok "Service holati: active"
else
    warn "Service holati: $STATUS"
    echo "  Logni ko'ring: journalctl -u attendance-api -n 30"
fi

API_OK=false
for i in $(seq 1 15); do
    if curl -sf "http://localhost:$PORT/api/v1/health" > /dev/null 2>&1; then
        API_OK=true
        break
    fi
    sleep 2
done

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
if $API_OK; then
    ok "O'RNATISH MUVAFFAQIYATLI YAKUNLANDI"
    echo ""
    echo "  Stream:   http://localhost:$PORT/api/v1/stream"
    echo "  Docs:     http://localhost:$PORT/docs"
    echo "  Loglar:   journalctl -fu attendance-api"
    echo "  To'xtatish: systemctl stop attendance-api"
    echo "  Qayta ishga tushirish: systemctl restart attendance-api"
else
    warn "API javob bermadi (service ishga tushmoqda bo'lishi mumkin)"
    echo "  Logni ko'ring: journalctl -u attendance-api -n 50"
fi
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
