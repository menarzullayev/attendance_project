#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────
# SAS — Sammu Attendance System — One-Click Startup
#
# Lokal PC (GUI bilan):     bash scripts/sas_start.sh
# Server / SSH (headless):  bash scripts/sas_start.sh --headless
# To'xtatish:               bash scripts/sas_start.sh stop
# Holat:                    bash scripts/sas_start.sh status
# ─────────────────────────────────────────────────────────────────
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDS_DIR="$ROOT/.sas-pids"
HEADLESS=false
MODE="start"

# ─── Ranglar ───
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m'

ok()   { echo -e "  ${GREEN}✓${NC} $1"; }
warn() { echo -e "  ${YELLOW}⚠${NC} $1"; }
err()  { echo -e "  ${RED}✗${NC} $1"; }
info() { echo -e "  ${BLUE}→${NC} $1"; }

# ─── Argument'lar ───
for arg in "$@"; do
    case "$arg" in
        --headless) HEADLESS=true ;;
        stop)       MODE="stop" ;;
        status)     MODE="status" ;;
        restart)    MODE="restart" ;;
        *)          ;;
    esac
done

mkdir -p "$PIDS_DIR"

# ─── ENV — barcha config + maxfiy ma'lumotlar lokal .env fayldan o'qiladi ───
# (.env gitignored; "cp .env.example .env" qilib to'ldiring)
# shellcheck source=scripts/load_env.sh
source "$ROOT/scripts/load_env.sh"

# Non-secret defaultlar (agar .env da ko'rsatilmagan bo'lsa)
export ENVIRONMENT="${ENVIRONMENT:-development}"
export DB_HOST="${DB_HOST:-localhost}"
export DB_PORT="${DB_PORT:-5434}"
export DB_NAME="${DB_NAME:-sas}"
export DB_USER="${DB_USER:-sas_dev}"
export REDIS_HOST="${REDIS_HOST:-localhost}"
export REDIS_PORT="${REDIS_PORT:-6379}"
export MASTER_SYNC_ENABLED="${MASTER_SYNC_ENABLED:-false}"
export MASTER_SYNC_ENDPOINT="${MASTER_SYNC_ENDPOINT:-}"
export DETECTION_MODEL="${DETECTION_MODEL:-yolov11n-face}"
export RECOGNITION_MODEL="${RECOGNITION_MODEL:-arcface_r50}"
# Maxfiy (DB_PASSWORD, YII2_API_TOKEN, CAMERA_SOURCE) — .env dan keldi, load_env tekshirdi
CAMERA_URL="$CAMERA_SOURCE"

# ─── STOP ───
stop_all() {
    echo -e "\n${YELLOW}▶ SAS to'xtatilmoqda...${NC}"
    for pidfile in "$PIDS_DIR"/*.pid; do
        [ -f "$pidfile" ] || continue
        name=$(basename "$pidfile" .pid)
        pid=$(cat "$pidfile")
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null && ok "$name (pid=$pid) to'xtatildi" || warn "$name to'xtatishda xato"
        fi
        rm -f "$pidfile"
    done
    ok "Hammasi to'xtatildi"
}

# ─── STATUS ───
show_status() {
    echo -e "\n${BLUE}▶ SAS holati${NC}"
    docker ps --filter "name=sas-" --format "  Docker: {{.Names}} — {{.Status}}"
    for pidfile in "$PIDS_DIR"/*.pid; do
        [ -f "$pidfile" ] || continue
        name=$(basename "$pidfile" .pid)
        pid=$(cat "$pidfile")
        if kill -0 "$pid" 2>/dev/null; then
            ok "$name (pid=$pid) — ishlaydi"
        else
            err "$name (pid=$pid) — to'xtagan"
            rm -f "$pidfile"
        fi
    done
}

# ─── HELPERS ───
run_bg() {
    local name="$1"; shift
    local logfile="/tmp/sas-${name}.log"
    nohup "$@" > "$logfile" 2>&1 < /dev/null &
    local pid=$!
    echo "$pid" > "$PIDS_DIR/${name}.pid"
    disown "$pid"
    ok "$name (pid=$pid)  →  tail -f $logfile"
}

wait_postgres() {
    local tries=0
    while ! docker exec sas-postgres pg_isready -U sas_dev -d sas -q 2>/dev/null; do
        tries=$((tries+1))
        [ "$tries" -gt 20 ] && { err "Postgres 20s ichida tayyor bo'lmadi"; exit 1; }
        sleep 1
    done
}

# ─── MAIN START ───
start_all() {
    echo -e "\n${GREEN}━━━ SAS Sammu Attendance System — Ishga tushirish ━━━${NC}"
    [ "$HEADLESS" = true ] && echo -e "  ${BLUE}Headless mode (server/SSH)${NC}" \
                           || echo -e "  ${BLUE}GUI mode (lokal demo)${NC}"
    echo ""

    # 1. Docker
    echo -e "${BLUE}[1/5]${NC} PostgreSQL + Redis..."
    docker compose -f "$ROOT/deploy/docker/docker-compose.yml" up -d postgres redis > /dev/null 2>&1
    wait_postgres
    ok "PostgreSQL port 5434"
    ok "Redis port 6379"

    # 2. Migrations
    echo -e "\n${BLUE}[2/5]${NC} Migrations..."
    cd "$ROOT/apps/backend"
    "$ROOT/.venv/bin/alembic" upgrade head -q 2>&1 | grep -v "^$" | head -3 || true
    ok "Migrations OK"
    cd "$ROOT"

    # 3. Incremental sync (faqat MASTER_SYNC_ENABLED=true bo'lsa)
    echo -e "\n${BLUE}[3/5]${NC} Yangi xodimlarni tekshirish (incremental sync)..."
    if [ "${MASTER_SYNC_ENABLED:-false}" = "true" ] && [ -n "${YII2_API_TOKEN:-}" ]; then
        bash "$ROOT/scripts/run_with_gpu.sh" "$ROOT/.venv/bin/python" \
            "$ROOT/scripts/sync_users.py" \
            --endpoint "$MASTER_SYNC_ENDPOINT" \
            --token "$YII2_API_TOKEN" \
            2>&1 | grep -E "incremental:|new_enrolled|no new workers|sync_users result" \
                 | grep -v onnxruntime | head -5
        ok "Sync tugadi"
    else
        warn "MASTER_SYNC_ENABLED=false — sync o'tkazib yuborildi"
    fi

    # 4. FastAPI Backend + Frontend
    echo -e "\n${BLUE}[4/6]${NC} FastAPI Backend (port 8000)..."
    cd "$ROOT/apps/backend"
    run_bg "backend" \
        env DB_HOST="$DB_HOST" DB_PORT="$DB_PORT" DB_NAME="$DB_NAME" \
            DB_USER="$DB_USER" DB_PASSWORD="$DB_PASSWORD" \
            REDIS_HOST="$REDIS_HOST" REDIS_PORT="$REDIS_PORT" \
            ENVIRONMENT="$ENVIRONMENT" JWT_ALGORITHM="${JWT_ALGORITHM:-HS256}" \
            MASTER_SYNC_ENABLED="$MASTER_SYNC_ENABLED" \
            MASTER_SYNC_ENDPOINT="$MASTER_SYNC_ENDPOINT" \
            YII2_API_TOKEN="$YII2_API_TOKEN" \
        "../../.venv/bin/python" -m uvicorn main:app \
            --host 0.0.0.0 --port 8000 --log-level warning
    cd "$ROOT"
    # Wait for backend to be ready
    local tries=0
    until curl -sf http://localhost:8000/api/v1/health >/dev/null 2>&1; do
        tries=$((tries+1)); [ "$tries" -gt 15 ] && { warn "Backend 15s da tayyor bo'lmadi"; break; }
        sleep 1
    done
    ok "FastAPI Backend → http://localhost:8000/docs"

    echo -e "\n${BLUE}[5/6]${NC} Next.js Frontend (port 3000)..."
    cd "$ROOT/apps/frontend"
    run_bg "frontend" \
        env NEXT_PUBLIC_API_URL="http://localhost:8000" \
            NEXT_PUBLIC_WS_URL="ws://localhost:8000/ws/events" \
        pnpm dev
    cd "$ROOT"
    ok "Frontend → http://localhost:3000"

    # 5. Celery (worker-sync + beat)  [formerly 4]
    echo -e "\n${BLUE}[6/6]${NC} Celery (sync + beat)..."
    cd "$ROOT/apps/worker-sync"
    run_bg "celery-worker" \
        "../../.venv/bin/celery" -A celery_app worker \
        --loglevel=warning --concurrency=4 --queues=sync,notifications
    run_bg "celery-beat" \
        "../../.venv/bin/celery" -A celery_app beat \
        --loglevel=warning --schedule="$ROOT/.celery-beat-schedule"
    cd "$ROOT"

    # Recognition pipeline
    echo -e "\n${BLUE}  ↳${NC} Recognition pipeline..."
    HEADLESS_FLAG=""
    [ "$HEADLESS" = true ] && HEADLESS_FLAG="--headless"

    if [ "$HEADLESS" = true ]; then
        # Server: background, headless
        run_bg "recognition" \
            bash "$ROOT/scripts/run_with_gpu.sh" \
            "$ROOT/.venv/bin/python" "$ROOT/scripts/recognize_tracked.py" \
            --url "$CAMERA_URL" $HEADLESS_FLAG
        echo ""
        echo -e "${GREEN}━━━ SAS ishga tushdi (headless) ━━━${NC}"
        echo ""
        echo "  Holat:     bash scripts/sas_start.sh status"
        echo "  Eventlar:  docker exec sas-postgres psql -U sas_dev -d sas -c 'SELECT * FROM recognition_events ORDER BY seen_at DESC LIMIT 10'"
        echo "  To'xtatish: bash scripts/sas_start.sh stop"
        echo ""
        echo "  Loglar:"
        echo "    Recognition:   tail -f /tmp/sas-recognition.log"
        echo "    Celery worker: tail -f /tmp/sas-celery-worker.log"
        echo "    Celery beat:   tail -f /tmp/sas-celery-beat.log"
    else
        # Lokal: foreground, GUI oyna ochiladi
        echo ""
        echo -e "${GREEN}━━━ SAS ishga tushdi (GUI) ━━━${NC}"
        echo ""
        echo "  Recognition oynasi ochilmoqda..."
        echo "  Hotkeys: Q=yopish  S=screenshot"
        echo ""
        bash "$ROOT/scripts/run_with_gpu.sh" \
            "$ROOT/.venv/bin/python" "$ROOT/scripts/recognize_tracked.py" \
            --url "$CAMERA_URL"
        # GUI yopilganda hammani to'xtatamiz
        stop_all
    fi
}

# ─── DISPATCH ───
case "$MODE" in
    start)   start_all ;;
    stop)    stop_all ;;
    restart) stop_all; sleep 2; start_all ;;
    status)  show_status ;;
esac
