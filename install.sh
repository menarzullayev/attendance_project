#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════════════
#  Sammu Attendance System (Attendance) — Native Installer
#  Docker kerak emas. SQLite ishlatiladi.
#
#  Talablar: Ubuntu 22.04 / 24.04 · Python 3.12+ · GPU (ixtiyoriy)
#
#  Ishlatish:
#    1. Kamerangiz RTSP URL ni .env ga yozing:
#         nano .env     →  CAMERA_SOURCE=rtsp://...
#    2. O'rnatishni boshlang:
#         sudo bash install.sh
#
#  Muvaffaqiyatli o'rnatilgandan so'ng tizim har boot'da avtomatik ishga tushadi.
#  API: http://localhost:8000/docs
# ═══════════════════════════════════════════════════════════════════════════
set -euo pipefail

# ─── Sozlamalar ────────────────────────────────────────────────────────────
INSTALL_DIR="${INSTALL_DIR:-/opt/attendance}"
APP_USER="${APP_USER:-attendance}"
LOG_DIR="/var/log/attendance"
STORAGE_DIR="/var/storage/attendance"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ─── Ranglar ───────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; BLUE='\033[0;34m'; NC='\033[0m'
ok()   { echo -e "  ${GREEN}✓${NC} $1"; }
warn() { echo -e "  ${YELLOW}⚠${NC} $1"; }
err()  { echo -e "  ${RED}✗${NC} $1"; }
step() { echo -e "\n${BLUE}▶ $1${NC}"; }

# ─── Root tekshiruvi ───────────────────────────────────────────────────────
if [ "$(id -u)" -ne 0 ]; then
    err "Bu skript root sifatida ishga tushirilishi kerak: sudo bash install.sh"
    exit 1
fi

echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  Sammu Attendance System — O'rnatish${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

# ─── 1. Konfiguratsiya fayli tekshiruvi ───────────────────────────────────
step "1/7  Konfiguratsiya fayli"

# Yangi sxema (in.env/out.env, 2-instance) yoki legacy .env'ni qabul qiladi.
ENV_SRC=""
for candidate in "$SCRIPT_DIR/in.env" "$SCRIPT_DIR/.env" "$SCRIPT_DIR/out.env"; do
    if [ -f "$candidate" ]; then
        ENV_SRC="$candidate"
        break
    fi
done

if [ -z "$ENV_SRC" ]; then
    err "Konfiguratsiya fayli topilmadi (in.env, .env yoki out.env)"
    err "Repo ichida in.env / out.env tayyor — qaytadan clone qiling yoki paketdan oling."
    exit 1
fi

if grep -qE '__CHANGE_ME__|USER:PASSWORD@KAMERA_IP|LOGIN:PAROL@KAMERA_IP|LOGIN:PAROL@OUT_CAMERA_IP' "$ENV_SRC"; then
    err "$(basename "$ENV_SRC") hali to'ldirilmagan. Quyidagilarni o'zgartiring:"
    err "  CAMERA_SOURCE=rtsp://LOGIN:PAROL@KAMERA_IP:554/..."
    err "  YII2_API_TOKEN=..."
    err "Keyin: sudo bash install.sh"
    exit 1
fi

# Env fayldan o'zgaruvchilarni o'qish
set -a; source "$ENV_SRC"; set +a
ok "$(basename "$ENV_SRC") tekshirildi"

# ─── 2. Tizim paketlari ────────────────────────────────────────────────────
step "2/7  Tizim paketlari (apt)"

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq

# Python 3.12
if ! command -v python3.12 &>/dev/null; then
    apt-get install -y -qq software-properties-common
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update -qq
    apt-get install -y -qq python3.12 python3.12-venv python3.12-dev
fi
ok "Python $(python3.12 --version)"

# ffmpeg + OpenCV libraries
apt-get install -y -qq ffmpeg libgl1 libglib2.0-0 libgomp1 >/dev/null 2>&1 || true
ok "ffmpeg + OpenCV kutubxonalari"

# ─── 3. uv o'rnatish ──────────────────────────────────────────────────────
step "3/7  uv (Python package manager)"

if ! command -v uv &>/dev/null; then
    apt-get install -y -qq curl
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$HOME/.local/bin:/root/.local/bin:$PATH"
    UV_BIN=$(command -v uv 2>/dev/null || echo "$HOME/.local/bin/uv")
    [ -f "$UV_BIN" ] && cp "$UV_BIN" /usr/local/bin/uv && chmod 755 /usr/local/bin/uv
fi
ok "uv $(uv --version)"

# ─── 4. Foydalanuvchi va fayl tizimi ──────────────────────────────────────
step "4/7  Foydalanuvchi va fayl tizimi"

if ! id "$APP_USER" &>/dev/null; then
    useradd --system --shell /bin/bash --create-home --home-dir "/home/$APP_USER" "$APP_USER"
    ok "Foydalanuvchi yaratildi: $APP_USER"
else
    ok "Foydalanuvchi mavjud: $APP_USER"
fi

mkdir -p "$LOG_DIR" "$STORAGE_DIR" "$INSTALL_DIR"
chown -R "$APP_USER:$APP_USER" "$LOG_DIR" "$STORAGE_DIR" "$INSTALL_DIR"

# Kodni ko'chirish
rsync -a --delete \
    --exclude=".git" \
    --exclude="__pycache__" \
    --exclude=".venv" \
    --exclude=".env" \
    --exclude="*.pyc" \
    "$SCRIPT_DIR/" "$INSTALL_DIR/"
chown -R "$APP_USER:$APP_USER" "$INSTALL_DIR"
ok "Kod ko'chirildi: $INSTALL_DIR"

# .env ni ko'chirish (relative path — ATTENDANCE_HOME orqali resolve)
cp "$ENV_SRC" "$INSTALL_DIR/.env"
if ! grep -q '^ATTENDANCE_HOME=' "$INSTALL_DIR/.env"; then
    echo "ATTENDANCE_HOME=$INSTALL_DIR" >> "$INSTALL_DIR/.env"
fi
chmod 600 "$INSTALL_DIR/.env"
chown "$APP_USER:$APP_USER" "$INSTALL_DIR/.env"
ok ".env sozlandi (ATTENDANCE_HOME=$INSTALL_DIR, DB_PATH=data/attendance.db)"

# ─── 5. Python kutubxonalari ──────────────────────────────────────────────
step "5/7  Python kutubxonalari"

sudo -u "$APP_USER" bash -c "cd '$INSTALL_DIR/apps/backend' && uv sync --no-dev"
ok "Asosiy kutubxonalar o'rnatildi"

# GPU onnxruntime (ixtiyoriy)
sudo -u "$APP_USER" bash -c "
    cd '$INSTALL_DIR/apps/backend' && \
    uv pip install --python '$INSTALL_DIR/apps/backend/.venv/bin/python' \
        onnxruntime-gpu==1.20.1 \
        nvidia-cuda-runtime-cu12==12.4.127 \
        nvidia-cublas-cu12==12.4.5.8 \
        nvidia-cudnn-cu12==9.1.0.70
" 2>/dev/null && ok "GPU (CUDA) paketlari o'rnatildi" \
             || warn "GPU paketlari o'rnatilmadi — CPU rejimida ishlaydi"

# ─── 6. Migratsiyalar ─────────────────────────────────────────────────────
step "6/7  Database migratsiyalari"

mkdir -p "$INSTALL_DIR/data"
chown "$APP_USER:$APP_USER" "$INSTALL_DIR/data"

sudo -u "$APP_USER" bash -c "
    set -a; source '$INSTALL_DIR/.env'; set +a
    cd '$INSTALL_DIR/apps/backend'
    uv run alembic upgrade head
"
ok "Migratsiyalar bajarildi"

# ─── 7. Systemd service ───────────────────────────────────────────────────
step "7/7  Systemd service o'rnatilmoqda"

sed "s|/opt/attendance|$INSTALL_DIR|g" \
    "$INSTALL_DIR/deploy/systemd/attendance-api.service" \
    > /etc/systemd/system/attendance-api.service

systemctl daemon-reload
systemctl enable attendance-api
systemctl restart attendance-api
ok "attendance-api service o'rnatildi va ishga tushirildi"

# ─── Tekshiruv ────────────────────────────────────────────────────────────
echo ""
echo -e "${BLUE}▶ Tekshiruv (30s kutilmoqda)...${NC}"
API_OK=false
for _ in $(seq 1 15); do
    if curl -sf http://localhost:8000/api/v1/health >/dev/null 2>&1; then
        API_OK=true; break
    fi
    sleep 2
done

echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
if [ "$API_OK" = true ]; then
    echo -e "${GREEN}  ✓ O'rnatish muvaffaqiyatli tugadi!${NC}"
    echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    echo "  API:       http://localhost:8000/docs"
    echo "  Health:    http://localhost:8000/api/v1/health"
    echo ""
    echo "  Tizim yoqilganda avtomatik ishga tushadi (systemd)."
    echo ""
    echo "  Foydali buyruqlar:"
    echo "    systemctl status attendance-api          # holat"
    echo "    journalctl -fu attendance-api            # loglar (real vaqt)"
    echo "    systemctl restart attendance-api         # qayta ishga tushirish"
    echo "    nano $INSTALL_DIR/.env            # konfiguratsiya"
else
    echo -e "${YELLOW}  ⚠ O'rnatildi, lekin API 30s da javob bermadi.${NC}"
    echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo ""
    echo "  Loglarni tekshiring:"
    echo "    journalctl -u attendance-api -n 50"
    echo "    systemctl status attendance-api"
fi
echo ""
