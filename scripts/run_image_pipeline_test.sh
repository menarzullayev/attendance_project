#!/usr/bin/env bash
# Stop → clean logs/DB → enroll Mansurbek from JPG → start with synthetic camera video
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
VIDEO="$ROOT/test_data/workers/Mansurbek/Mansurbek_track_test.mp4"
ENV_FILE="$ROOT/.env"
ENV_BACKUP="$ROOT/.env.before_image_test"

echo -e "${GREEN}▶ 1. Server to'xtatish${NC}"
./attendance stop 2>/dev/null || true
pkill -9 -f "attendance-server" 2>/dev/null || true
sleep 1

echo -e "${GREEN}▶ 2. Loglar tozalash${NC}"
rm -f logs/*.log logs/*.zip 2>/dev/null || true
mkdir -p logs

echo -e "${GREEN}▶ 3. Bazani tozalash${NC}"
rm -f data/attendance.db data/attendance.db-shm data/attendance.db-wal
mkdir -p data

echo -e "${GREEN}▶ 4. Test video (rasm → qora → loop)${NC}"
bash scripts/prepare_mansurbek_track_video.sh

echo -e "${GREEN}▶ 5. .env — video_file rejimi${NC}"
if [ -f "$ENV_FILE" ] && [ ! -f "$ENV_BACKUP" ]; then
    cp "$ENV_FILE" "$ENV_BACKUP"
fi
touch "$ENV_FILE"

set_env() {
    local key="$1" val="$2"
    if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
        sed -i "s|^${key}=.*|${key}=${val}|" "$ENV_FILE"
    else
        echo "${key}=${val}" >> "$ENV_FILE"
    fi
}

set_env "CAMERA_1_MODE" "video_file"
set_env "CAMERA_1_SOURCE" "$VIDEO"
set_env "CAMERA_1_ID" "1"
set_env "TARGET_FPS" "5.0"
set_env "MASTER_SYNC_ENABLED" "false"
set_env "DB_PATH" "data/attendance.db"

echo -e "${GREEN}▶ 6. Mansurbek enrollment (test rasm)${NC}"
export ATTENDANCE_HOME="$ROOT"
export PYTHONPATH="$ROOT/apps/backend"
# Use ~/.cache models unless delivery bundle models/ exists
if [ -f "$ROOT/models/detection/yolov11n-face.onnx" ]; then
    export MODELS_DETECTION_DIR="$ROOT/models/detection"
fi
if [ -f "$ROOT/models/insightface/buffalo_l/w600k_r50.onnx" ]; then
    export MODELS_INSIGHTFACE_DIR="$ROOT/models/insightface"
fi
"$ROOT/.venv/bin/python" scripts/bootstrap_mansurbek_image_test.py

echo -e "${GREEN}▶ 7. Pipeline simulyatsiyasi (rasm video → track → event)${NC}"
export SAVE_SNAPSHOTS=false
"$ROOT/.venv/bin/python" scripts/simulate_track_from_video.py

echo ""
echo -e "${GREEN}▶ 8. Server ishga tushirish (ixtiyoriy — live stream)${NC}"
echo -e "${YELLOW}Eslatma:${NC} video_file + asyncio rejimida kamera thread ba'zan 1 kadrda to'xtaydi."
echo "  To'liq E2E tekshiruv uchun yuqoridagi simulate yetarli."
echo ""
echo "  curl -s http://localhost:8000/api/v1/attendance/today"
echo "  ./attendance start"
