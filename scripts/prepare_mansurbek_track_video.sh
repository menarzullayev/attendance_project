#!/usr/bin/env bash
# Loopable test video: face visible → black (track expires) → repeat
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMG="$ROOT/test_data/workers/Mansurbek/Mansurbek.jpg"
OUT="$ROOT/test_data/workers/Mansurbek/Mansurbek_track_test.mp4"

if [ ! -f "$IMG" ]; then
    echo "Missing: $IMG"
    exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "ffmpeg required: sudo apt install ffmpeg"
    exit 1
fi

# 6s face @ 5fps + 4s black @ 5fps → BYTETrack expires after ~2s no-face
ffmpeg -y -hide_banner -loglevel error \
    -loop 1 -t 6 -framerate 5 -i "$IMG" \
    -f lavfi -t 4 -i "color=black:s=1280x720:r=5" \
    -filter_complex "[0:v]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1[face];[face][1:v]concat=n=2:v=1:a=0[out]" \
    -map "[out]" -c:v libx264 -pix_fmt yuv420p "$OUT"

echo "Created: $OUT ($(du -h "$OUT" | cut -f1))"
