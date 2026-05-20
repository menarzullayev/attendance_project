#!/usr/bin/env bash
# Source this script to enable GPU mode for onnxruntime-gpu.
#
# Usage:
#   source scripts/setup_cuda_env.sh
#   python scripts/test_detection.py
#
# Or use the wrapper:
#   bash scripts/run_with_gpu.sh python scripts/test_detection.py

VENV="${VENV:-/home/nsn/Workspace/sammu/attendance_project/.venv}"
PKGS="$VENV/lib/python3.12/site-packages/nvidia"

if [ ! -d "$PKGS" ]; then
    echo "✗ NVIDIA Python wheels not found in $PKGS"
    echo "  Install: uv pip install --python $VENV/bin/python \\"
    echo "    nvidia-cuda-runtime-cu12 nvidia-cuda-nvrtc-cu12 \\"
    echo "    nvidia-cublas-cu12 nvidia-cudnn-cu12 \\"
    echo "    nvidia-curand-cu12 nvidia-cufft-cu12 nvidia-cusparse-cu12"
    return 1 2>/dev/null || exit 1
fi

# Build LD_LIBRARY_PATH from all installed nvidia/* packages
NVIDIA_LIBS=""
for dir in "$PKGS"/*/lib; do
    [ -d "$dir" ] && NVIDIA_LIBS="$NVIDIA_LIBS:$dir"
done
NVIDIA_LIBS="${NVIDIA_LIBS#:}"  # strip leading colon

export LD_LIBRARY_PATH="$NVIDIA_LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export CUDA_HOME="$VENV/lib/python3.12/site-packages/nvidia/cuda_runtime"

echo "✓ CUDA env configured (LD_LIBRARY_PATH set)"
echo "  Libs from: $PKGS/*/lib"
