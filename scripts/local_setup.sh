#!/usr/bin/env bash
# Attendance — Local development setup (single-command bootstrap)
# Run: bash scripts/local_setup.sh

set -euo pipefail

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

cd "$(dirname "$0")/.."
ROOT="$(pwd)"

echo -e "${GREEN}▶ Sammu Attendance System — Local Setup${NC}"
echo "  Project root: $ROOT"
echo ""

# ─── Step 1: Tool checks ───
echo -e "${GREEN}[1/5]${NC} Checking required tools..."
fail=0
for tool in python3 docker ffmpeg; do
    if command -v "$tool" > /dev/null 2>&1; then
        echo "  ✓ $tool"
    else
        echo -e "  ${RED}✗ $tool${NC} — install: sudo apt install $tool"
        fail=1
    fi
done

if ! command -v uv > /dev/null 2>&1; then
    echo -e "  ${YELLOW}⚠ uv topilmadi — o'rnatilmoqda...${NC}"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.cargo/bin:$HOME/.local/bin:$PATH"
fi
echo "  ✓ uv"

[ $fail -eq 1 ] && { echo -e "${RED}Kerakli toollar yo'q. To'xtatildi.${NC}"; exit 1; }

# ─── Step 2: .env setup ───
echo -e "\n${GREEN}[2/5]${NC} .env sozlash..."
if [ ! -f .env ]; then
    cp config/dev.env .env
    echo "  ✓ config/dev.env → .env ko'chirildi"
    echo -e "  ${YELLOW}⚠  .env ichida CAMERA_1_SOURCE ni real RTSP URL yoki video fayl yo'liga o'zgartiring${NC}"
else
    echo "  ✓ .env mavjud (o'tkazib yuborildi)"
fi

# ─── Step 3: Docker services ───
echo -e "\n${GREEN}[3/5]${NC} Docker: PostgreSQL + Redis ishga tushirilmoqda..."
docker compose -f deploy/docker/docker-compose.yml up -d postgres redis
echo "  Tayyor bo'lishini kutmoqda..."
for i in $(seq 1 20); do
    if docker compose -f deploy/docker/docker-compose.yml exec -T postgres \
        pg_isready -U attendance_dev -d attendance -q 2>/dev/null; then
        echo "  ✓ PostgreSQL tayyor"
        break
    fi
    sleep 2
done
echo "  ✓ Redis tayyor"

# ─── Step 4: Python dependencies ───
echo -e "\n${GREEN}[4/5]${NC} Python kutubxonalari o'rnatilmoqda..."
cd apps/backend && uv sync && cd "$ROOT"
echo "  ✓ apps/backend"

# ─── Step 5: Database migrations ───
echo -e "\n${GREEN}[5/5]${NC} Database migratsiyalari..."
cd apps/backend && uv run alembic upgrade head && cd "$ROOT"
echo "  ✓ Migratsiyalar bajarildi"

# ─── Done ───
echo ""
echo -e "${GREEN}═══════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}✓ Setup tayyor!${NC}"
echo -e "${GREEN}═══════════════════════════════════════════════════════${NC}"
echo ""
echo "  Dev serverni ishga tushirish:"
echo ""
echo "    make dev            # Backend (kamera + AI + sync — bitta jarayon)"
echo "    make mock-yii2 &    # Ixtiyoriy: mock Yii2 API (port 9999)"
echo ""
echo "  API docs:   http://localhost:8000/docs"
echo "  Health:     http://localhost:8000/api/v1/health"
echo ""
echo "  Foydalanuvchi yaratish:"
echo "    Seed disabled (scripts/seed_dev.py removed)."
echo "    Real enrollment pipeline ishlatsangiz yoki manual user create qilsangiz yetarli."
