# ─── Stage 1: wheels ────────────────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

# CPU onnxruntime by default.
# GPU build: docker build --build-arg ONNX_PKG="onnxruntime-gpu==1.27.0" .
ARG ONNX_PKG="onnxruntime==1.27.0"

# Every version comes from apps/backend/uv.lock, the lock production is built from: hand-written pins
# here drifted from it until onnxruntime-gpu 1.20.1 left PyPI and the GPU image stopped building.
# Only the onnxruntime flavour is chosen here. A GPU image keeps the lock's CUDA 13 wheels; a CPU image
# drops them. --no-deps: the export is the whole closure, and insightface's own dependency on the CPU
# "onnxruntime" must not come back in next to onnxruntime-gpu (the lock overrides it away).
COPY apps/backend/pyproject.toml apps/backend/uv.lock /tmp/lock/
RUN pip install --no-cache-dir uv==0.11.21 \
    && cd /tmp/lock \
    && CUDA_SKIP="" \
    && if ! echo "${ONNX_PKG}" | grep -q gpu; then \
         for p in nvidia-cuda-runtime nvidia-cuda-nvrtc nvidia-nvjitlink nvidia-cublas nvidia-cufft \
                  nvidia-curand nvidia-cudnn-cu13; do CUDA_SKIP="$CUDA_SKIP --no-emit-package $p"; done; \
       fi \
    && uv export --frozen --no-dev --no-hashes --no-emit-project --no-emit-package onnxruntime-gpu $CUDA_SKIP \
         -o /tmp/requirements.txt \
    && pip install --no-cache-dir --user --no-deps -r /tmp/requirements.txt "${ONNX_PKG}"

# ─── Stage 2: runtime ───────────────────────────────────────────────────────────
# bookworm (Debian 12) is pinned explicitly:
#   - trixie (Debian 13) rejects NVIDIA repo's SHA1-signed keyring
#   - bookworm has the looser GnuPG policy needed for the cuda-keyring package
FROM python:3.12-slim-bookworm

# libglib2.0-0: OpenCV; libgomp1: ONNXRuntime multi-threading
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /root/.local /root/.local

WORKDIR /app
COPY apps/backend/ .

# AI models baked into the image.
# Detection model at /app/models/detection/, InsightFace bundle at /root/.insightface/models/.
# Both paths match MODELS_DETECTION_DIR and MODELS_INSIGHTFACE_DIR env vars.
COPY models/detection/ /app/models/detection/
COPY models/insightface/ /root/.insightface/models/

# GPU image: CUDA 13 + cuDNN come from the lock's wheels (no apt CUDA). Needs nvidia-container-toolkit on the
# host and --gpus at runtime. In a CPU image these directories do not exist, which is harmless.
ENV ATTENDANCE_HOME=/app \
    LD_LIBRARY_PATH=/root/.local/lib/python3.12/site-packages/nvidia/cu13/lib:/root/.local/lib/python3.12/site-packages/nvidia/cudnn/lib \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/root/.local/bin:$PATH

# No EXPOSE / HEALTHCHECK — headless worker has no HTTP server.
# Workers' liveness is observable via container logs (docker logs).

CMD ["python", "-m", "runner"]
