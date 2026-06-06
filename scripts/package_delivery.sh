#!/usr/bin/env bash
# Build university delivery archive: dist/attendance-university-YYYY-MM-DD.tar.gz
#
# Konfiguratsiya (RTSP, token) paketga QOTIRILMAYDI — universitet .env ni o'zi to'ldiradi.
#
# Usage:
#   make package
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VERSION="$(date +%Y-%m-%d)"
OUT="dist/attendance-university-${VERSION}"
ARCHIVE="dist/attendance-university-${VERSION}.tar.gz"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'

if [ ! -x "dist/binary/attendance-server" ]; then
    echo "Binary topilmadi — build qilinmoqda (make binary)..."
    make binary
fi

echo -e "${GREEN}▶ Delivery paket yig'ilmoqda...${NC}"
rm -rf "$OUT"
mkdir -p "$OUT/data" "$OUT/logs" "$OUT/dist/binary" "$OUT/config"

cp attendance "$OUT/attendance"
chmod +x "$OUT/attendance"
cp dist/binary/attendance-server "$OUT/dist/binary/attendance-server"

# Faqat shablon — RTSP/token universitetda .env ga yoziladi (dinamik)
cp .env.example "$OUT/.env.example"
cp config/university.env.example "$OUT/config/university.env.example"
cp README-DELIVERY.md "$OUT/README.md"

mkdir -p "$OUT/docs"
cp docs/RUNBOOK.md "$OUT/docs/RUNBOOK.md" 2>/dev/null || true

tar -czf "$ARCHIVE" -C dist "$(basename "$OUT")"
echo ""
echo -e "${GREEN}✓ Tayyor: ${ARCHIVE}${NC}"
ls -lh "$ARCHIVE"
echo ""
echo -e "${YELLOW}Universitetda:${NC}"
echo "  tar -xzf $(basename "$ARCHIVE")"
echo "  cd attendance-university-${VERSION}"
echo "  cp .env.example .env && nano .env    # RTSP URL + Yii2 token"
echo "  ./attendance"
