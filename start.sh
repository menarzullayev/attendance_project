#!/bin/sh
set -e

# Parse --stream flag; strip it before forwarding remaining args to uvicorn.
# Streaming can also be enabled via STREAM_ENABLED=true in the env file.
STREAM=0
ARGS=""
for arg in "$@"; do
    case "$arg" in
        --stream) STREAM=1 ;;
        *) ARGS="${ARGS:+$ARGS }$arg" ;;
    esac
done

[ "${STREAM_ENABLED:-false}" = "true" ] && STREAM=1

if [ "$STREAM" = "1" ]; then
    export STREAM_ENABLED=true
    mediamtx /app/mediamtx.yml &
    echo "mediamtx RTSP server started on :8554"
fi

# shellcheck disable=SC2086
exec uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1 $ARGS
