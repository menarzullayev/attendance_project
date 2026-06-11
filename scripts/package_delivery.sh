#!/usr/bin/env bash
# Build university delivery ZIP: dist/attendance-university-YYYY-MM-DD.zip
#
# - GPU binary (self-contained CUDA)
# - AI models bundled (no HuggingFace download)
# - Store compression (fast build, ~2.5 GB)
#
# Usage: make package
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

VERSION="$(date +%Y-%m-%d)"
OUT="dist/attendance-university-${VERSION}"
ARCHIVE="dist/attendance-university-${VERSION}.zip"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

YOLO_SRC="${HOME}/.cache/sas_models/yolov11n-face.onnx"
IFACE_SRC="${HOME}/.insightface/models/buffalo_l"
R50_SRC="${IFACE_SRC}/w600k_r50.onnx"
LMK_SRC="${IFACE_SRC}/2d106det.onnx"

link_or_copy() {
    local src="$1" dst="$2"
    mkdir -p "$(dirname "$dst")"
    if ln "$src" "$dst" 2>/dev/null; then
        return 0
    fi
    cp -a "$src" "$dst"
}

if [ ! -f "$ROOT/in.env" ] && [ ! -f "$ROOT/out.env" ] && [ ! -f "$ROOT/.env" ]; then
    echo -e "${RED}✗ Konfiguratsiya topilmadi — in.env / out.env yarating (yoki legacy .env: cp .env.example .env)${NC}"
    exit 1
fi

echo -e "${GREEN}▶ Binary qayta yig'ilmoqda...${NC}"
make binary

missing=0
for f in "$YOLO_SRC" "$R50_SRC" "$LMK_SRC"; do
    if [ ! -f "$f" ]; then
        echo -e "${RED}✗ Model topilmadi: $f${NC}"
        missing=1
    fi
done
if [ "$missing" -ne 0 ]; then
    echo ""
    echo "Modellarni yuklash (bir marta, dev mashinada):"
    echo "  ./attendance start   # yoki enrollment ishga tushguncha kuting"
    echo "  yoki qo'lda: ~/.cache/sas_models va ~/.insightface/models/buffalo_l"
    exit 1
fi

echo -e "${GREEN}▶ Delivery ZIP yig'ilmoqda (Store — siqishsiz)...${NC}"
rm -rf "$OUT"
mkdir -p "$OUT/data" "$OUT/logs" "$OUT/dist/binary"
mkdir -p "$OUT/models/detection" "$OUT/models/insightface/buffalo_l"

cp attendance "$OUT/attendance"
chmod +x "$OUT/attendance"

echo "  Binary (hardlink)..."
link_or_copy "$ROOT/dist/binary/attendance-server" "$OUT/dist/binary/attendance-server"

echo "  AI modellar..."
link_or_copy "$YOLO_SRC" "$OUT/models/detection/yolov11n-face.onnx"
link_or_copy "$R50_SRC" "$OUT/models/insightface/buffalo_l/w600k_r50.onnx"
link_or_copy "$LMK_SRC" "$OUT/models/insightface/buffalo_l/2d106det.onnx"

if [ -f "$ROOT/in.env" ] && [ -f "$ROOT/out.env" ]; then
    cp "$ROOT/in.env" "$OUT/in.env"
    cp "$ROOT/out.env" "$OUT/out.env"
else
    echo -e "${YELLOW}⚠ in.env/out.env topilmadi — legacy fallback: .env ni bundlega kiritamiz.${NC}"
    [ -f "$ROOT/.env" ] && cp "$ROOT/.env" "$OUT/.env" || true
fi
[ -f .env.example ] && cp .env.example "$OUT/.env.example" || true
cp README-DELIVERY.md "$OUT/README.md"
cp PRODUCTION_CHECKLIST.md "$OUT/PRODUCTION_CHECKLIST.md" 2>/dev/null || true

mkdir -p "$OUT/docs"
cp docs/RUNBOOK.md "$OUT/docs/RUNBOOK.md" 2>/dev/null || true

rm -f "$ARCHIVE"
echo "  ZIP (store)..."
(
    cd dist
    zip -0 -r "$(basename "$ARCHIVE")" "$(basename "$OUT")"
)

echo ""
echo -e "${GREEN}✓ Tayyor: ${ARCHIVE}${NC}"
ls -lh "$ARCHIVE"
du -sh "$OUT"
echo ""
echo -e "${YELLOW}Universitetda:${NC}"
echo "  unzip $(basename "$ARCHIVE")"
echo "  cd attendance-university-${VERSION}"
echo "  ./attendance    # .env paketda — qo'shimcha sozlash shart emas"
