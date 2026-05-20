#!/usr/bin/env bash
# Wrapper to run any command with GPU/CUDA env configured.
#
# Usage:
#   bash scripts/run_with_gpu.sh python scripts/test_detection.py
#   bash scripts/run_with_gpu.sh make ai

set -euo pipefail

cd "$(dirname "$0")/.."
source scripts/setup_cuda_env.sh
exec "$@"
