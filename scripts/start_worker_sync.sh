#!/usr/bin/env bash
# SAS worker-sync Celery — beat + worker ishga tushurish
# Run: bash scripts/start_worker_sync.sh
# Stop: bash scripts/start_worker_sync.sh stop

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SYNC_DIR="$ROOT/apps/worker-sync"
PID_BEAT="$ROOT/.celery-beat.pid"
PID_WORKER="$ROOT/.celery-worker.pid"
LOG_DIR="/tmp"

# Config + maxfiy ma'lumotlar lokal .env fayldan (gitignored)
# shellcheck source=scripts/load_env.sh
source "$ROOT/scripts/load_env.sh"
export DB_HOST="${DB_HOST:-localhost}"
export DB_PORT="${DB_PORT:-5434}"
export DB_NAME="${DB_NAME:-sas}"
export DB_USER="${DB_USER:-sas_dev}"
export REDIS_HOST="${REDIS_HOST:-localhost}"
export REDIS_PORT="${REDIS_PORT:-6379}"
export MASTER_SYNC_ENABLED="${MASTER_SYNC_ENABLED:-false}"
export MASTER_SYNC_ENDPOINT="${MASTER_SYNC_ENDPOINT:-}"
export EDGE_NODE_ID="${EDGE_NODE_ID:-$(hostname)}"
export SYNC_BATCH_SIZE="${SYNC_BATCH_SIZE:-50}"

stop() {
    echo "Stopping worker-sync Celery..."
    [ -f "$PID_BEAT" ]   && kill "$(cat $PID_BEAT)"   2>/dev/null && rm -f "$PID_BEAT"
    [ -f "$PID_WORKER" ] && kill "$(cat $PID_WORKER)" 2>/dev/null && rm -f "$PID_WORKER"
    pkill -f "celery.*worker-sync" 2>/dev/null || true
    echo "Stopped."
}

status() {
    echo "=== Beat ==="
    [ -f "$PID_BEAT" ] && ps -p "$(cat $PID_BEAT)" 2>/dev/null || echo "not running"
    echo "=== Worker ==="
    [ -f "$PID_WORKER" ] && ps -p "$(cat $PID_WORKER)" 2>/dev/null || echo "not running"
}

start() {
    cd "$SYNC_DIR"

    echo "Starting worker-sync Celery worker..."
    nohup "$ROOT/.venv/bin/celery" -A celery_app worker \
        --loglevel=info \
        --concurrency=4 \
        --queues=sync,notifications \
        > "$LOG_DIR/celery-worker.log" 2>&1 &
    echo $! > "$PID_WORKER"
    echo "  Worker PID: $(cat $PID_WORKER)"

    echo "Starting worker-sync Celery beat (periodic tasks)..."
    nohup "$ROOT/.venv/bin/celery" -A celery_app beat \
        --loglevel=info \
        --schedule="$ROOT/.celery-beat-schedule" \
        > "$LOG_DIR/celery-beat.log" 2>&1 &
    echo $! > "$PID_BEAT"
    echo "  Beat PID: $(cat $PID_BEAT)"

    echo ""
    echo "Logs:"
    echo "  Worker : tail -f $LOG_DIR/celery-worker.log"
    echo "  Beat   : tail -f $LOG_DIR/celery-beat.log"
    echo ""
    echo "Periodic schedule:"
    echo "  push_events  — har 60s (recognition events → sammu.uz)"
    echo "  sync_users   — har kuni 03:00 UTC (workerlar DB yangilanadi)"
}

case "${1:-start}" in
    start)  start  ;;
    stop)   stop   ;;
    restart) stop; sleep 2; start ;;
    status) status ;;
    *) echo "Usage: $0 [start|stop|restart|status]"; exit 1 ;;
esac
