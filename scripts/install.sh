#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────
# Attendance — Birinchi marta o'rnatish (Ubuntu 22.04/24.04, NVIDIA GPU)
#
# Run: bash scripts/install.sh
# GPU yo'q bo'lsa: bash scripts/install.sh --no-gpu
# ─────────────────────────────────────────────────────────────────
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GPU=true

for arg in "$@"; do
    [ "$arg" = "--no-gpu" ] && GPU=false
done

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "  ${GREEN}✓${NC} $1"; }
warn() { echo -e "  ${YELLOW}⚠${NC} $1"; }
err()  { echo -e "  ${RED}✗${NC} $1"; exit 1; }
step() { echo -e "\n${GREEN}$1${NC}"; }

echo -e "${GREEN}"
echo "  ╔══════════════════════════════════════════════╗"
echo "  ║  Attendance — Sammu Attendance System — Install     ║"
echo "  ╚══════════════════════════════════════════════╝"
echo -e "${NC}"
echo "  Root: $ROOT"
[ "$GPU" = true ] && echo "  Mode: GPU (NVIDIA)" || echo "  Mode: CPU only (--no-gpu)"
echo ""

# ─── 1. Tizim paketlari ───
step "[1/7] Tizim paketlari (apt)..."
sudo apt-get update -qq
sudo apt-get install -y \
    python3 python3-pip python3-gi \
    ffmpeg \
    arp-scan \
    putty-tools \
    gstreamer1.0-tools \
    gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly \
    gstreamer1.0-libav \
    libgstreamer1.0-dev \
    python3-gst-1.0 \
    2>&1 | grep -E "^(Get|Setting up|Selecting)" | tail -10
ok "Tizim paketlari o'rnatildi"

# ─── 2. Docker ───
step "[2/7] Docker..."
if command -v docker &>/dev/null; then
    ok "Docker allaqachon bor ($(docker --version | cut -d' ' -f3))"
else
    warn "Docker yo'q — o'rnatilmoqda..."
    curl -fsSL https://get.docker.com | sudo bash
    sudo usermod -aG docker "$USER"
    warn "⚠ MUHIM: logout/login qiling docker guruhini olish uchun"
    ok "Docker o'rnatildi"
fi

# ─── 3. uv (Python package manager) ───
step "[3/7] uv (Python package manager)..."
if command -v uv &>/dev/null; then
    ok "uv allaqachon bor ($(uv --version))"
else
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    ok "uv o'rnatildi"
fi

# ─── 4. Python virtual env + asosiy paketlar ───
step "[4/7] Python virtual env (.venv)..."
cd "$ROOT"
if [ ! -d ".venv" ]; then
    uv venv .venv --python python3.12
    ok ".venv yaratildi"
else
    ok ".venv allaqachon bor"
fi

echo "  Asosiy paketlarni o'rnatish..."
uv pip install --python .venv/bin/python \
    insightface==0.7.3 \
    onnxruntime==1.20.1 \
    opencv-python==4.10.0.84 \
    numpy==1.26.4 \
    supervision==0.27.0 \
    psycopg==3.2.3 \
    "psycopg[binary]==3.2.3" \
    pgvector==0.3.6 \
    httpx==0.28.1 \
    celery==5.4.0 \
    redis==5.2.1 \
    loguru==0.7.3 \
    alembic==1.18.4 \
    sqlalchemy==2.0.36 \
    pydantic==2.10.3 \
    pydantic-settings==2.7.0 \
    fastapi==0.136.1 \
    uvicorn==0.47.0 \
    python-multipart==0.0.29 \
    scikit-image==0.26.0 \
    mako==1.3.12 \
    asyncpg==0.30.0 \
    defusedxml==0.7.1 \
    2>&1 | tail -5
ok "Asosiy paketlar o'rnatildi"

# ─── 5. GPU kutubxonalari ───
if [ "$GPU" = true ]; then
    step "[5/7] NVIDIA GPU kutubxonalari (CUDA 12)..."
    if nvidia-smi &>/dev/null; then
        GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
        ok "GPU aniqlandi: $GPU_NAME"
        uv pip install --python .venv/bin/python \
            onnxruntime-gpu==1.20.1 \
            nvidia-cuda-runtime-cu12==12.4.127 \
            nvidia-cuda-nvrtc-cu12==12.4.127 \
            nvidia-cublas-cu12==12.4.5.8 \
            nvidia-cudnn-cu12==9.1.0.70 \
            2>&1 | tail -5
        ok "NVIDIA GPU paketlari o'rnatildi"
    else
        warn "GPU topilmadi — onnxruntime-gpu o'tkazildi (CPU da ishlaydi)"
    fi
else
    step "[5/7] GPU: --no-gpu flag bilan o'tkazildi"
fi

# ─── 6. GStreamer Python binding ───
step "[6/7] GStreamer Python binding (gi)..."
SITE=$(.venv/bin/python -c "import site; print(site.getsitepackages()[0])")
if [ ! -L "$SITE/gi" ]; then
    if [ -d /usr/lib/python3/dist-packages/gi ]; then
        ln -sfn /usr/lib/python3/dist-packages/gi "$SITE/gi"
        ok "gi symlink yaratildi"
    else
        warn "python3-gi topilmadi — GStreamer Python'dan ishlamaydi"
    fi
else
    ok "gi symlink allaqachon bor"
fi

# Test
.venv/bin/python -c "import gi; gi.require_version('Gst','1.0'); from gi.repository import Gst; Gst.init(None); print(f'  GStreamer {Gst.version_string()} OK')" 2>/dev/null || warn "GStreamer test muvaffaqiyatsiz"

# ─── 7. AI modellarini yuklab olish ───
step "[7/7] AI modellarini yuklab olish..."

# YOLO face (10MB)
YOLO_PATH="$HOME/.cache/sas_models/yolov11n-face.onnx"
if [ ! -f "$YOLO_PATH" ]; then
    mkdir -p "$HOME/.cache/sas_models"
    echo "  YOLO v11n-face yuklanyapdi..."
    # Model HuggingFace'da — python orqali yuklaymiz
    .venv/bin/python -c "
import urllib.request, os
url='https://huggingface.co/AdamCodd/YOLOv11n-face-detection/resolve/main/yolov11n-face.onnx'
path=os.path.expanduser('~/.cache/sas_models/yolov11n-face.onnx')
urllib.request.urlretrieve(url, path)
print(f'  YOLO yuklab olindi: {os.path.getsize(path)//1024//1024}MB')
" 2>/dev/null && ok "YOLO model yuklab olindi" || warn "YOLO yuklab olishda xato (internet kerak)"
else
    ok "YOLO model allaqachon bor"
fi

# InsightFace modellari (buffalo_l, antelopev2)
echo "  InsightFace modellari (buffalo_l, antelopev2) yuklanmoqda..."
.venv/bin/python -c "
import insightface
for bundle in ['buffalo_l', 'antelopev2']:
    try:
        app = insightface.app.FaceAnalysis(name=bundle, providers=['CPUExecutionProvider'])
        app.prepare(ctx_id=0, det_size=(160,160))
        print(f'  ✓ {bundle} OK')
    except Exception as e:
        print(f'  ⚠ {bundle}: {e}')
" 2>/dev/null || warn "InsightFace model yuklab olishda xato"

# ─── Done ───
echo ""
echo -e "${GREEN}"
echo "  ╔══════════════════════════════════════════════════╗"
echo "  ║  O'rnatish yakunlandi!                            ║"
echo "  ╚══════════════════════════════════════════════════╝"
echo -e "${NC}"
echo "  Keyingi qadam:"
echo ""
echo "    bash scripts/attendance_start.sh          # GUI bilan ishga tushirish"
echo "    bash scripts/attendance_start.sh --headless  # Server mode"
echo ""
echo "  Agar Docker 'permission denied' chiqsa:"
echo "    newgrp docker   # Logout/login o'rniga"
echo ""
