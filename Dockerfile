# ─── Stage 1: wheels ────────────────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

# CPU onnxruntime by default.
# GPU build: docker build --build-arg ONNX_PKG="onnxruntime-gpu==1.22.0" .
ARG ONNX_PKG="onnxruntime==1.22.0"

# Every version comes from apps/backend/uv.lock, the lock production is built from: hand-written pins
# here drifted from it until onnxruntime-gpu 1.20.1 left PyPI and the GPU image stopped building.
# Only the onnxruntime flavour is chosen here; the CUDA wheels are left out because the GPU runtime
# stage installs CUDA from NVIDIA's apt repository.
COPY apps/backend/pyproject.toml apps/backend/uv.lock /tmp/lock/
RUN pip install --no-cache-dir uv==0.11.21 \
    && cd /tmp/lock \
    && uv export --frozen --no-dev --no-hashes --no-emit-project \
         --no-emit-package onnxruntime-gpu \
         --no-emit-package nvidia-cublas-cu12 --no-emit-package nvidia-cuda-nvrtc-cu12 \
         --no-emit-package nvidia-cuda-runtime-cu12 --no-emit-package nvidia-cudnn-cu12 \
         --no-emit-package nvidia-cufft-cu12 --no-emit-package nvidia-curand-cu12 \
         --no-emit-package nvidia-cusparse-cu12 --no-emit-package nvidia-nvjitlink-cu12 \
         -o /tmp/requirements.txt \
    && pip install --no-cache-dir --user -r /tmp/requirements.txt "${ONNX_PKG}"

# ─── Stage 2: runtime ───────────────────────────────────────────────────────────
# bookworm (Debian 12) is pinned explicitly:
#   - trixie (Debian 13) rejects NVIDIA repo's SHA1-signed keyring
#   - bookworm has the looser GnuPG policy needed for the cuda-keyring package
FROM python:3.12-slim-bookworm

ARG ONNX_PKG="onnxruntime==1.22.0"

# libglib2.0-0: OpenCV; libgomp1: ONNXRuntime multi-threading
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# cuDNN 9.5 + CUDA 12.4 compute libs for onnxruntime-gpu==1.22.0.
# Requires nvidia-container-toolkit on the host and --gpus flag at runtime.
RUN if echo "${ONNX_PKG}" | grep -q "gpu"; then \
        apt-get update && apt-get install -y --no-install-recommends curl \
        && curl -fsSL https://developer.download.nvidia.com/compute/cuda/repos/debian12/x86_64/cuda-keyring_1.1-1_all.deb \
               -o /tmp/cuda-keyring.deb \
        && dpkg -i /tmp/cuda-keyring.deb && rm /tmp/cuda-keyring.deb \
        && apt-get update && apt-get install -y --no-install-recommends \
               cuda-libraries-12-4 \
               cuda-nvrtc-12-4 \
               libcudnn9-cuda-12 \
        && apt-get purge -y --auto-remove curl \
        && rm -rf /var/lib/apt/lists/*; \
    fi

COPY --from=builder /root/.local /root/.local

WORKDIR /app
COPY apps/backend/ .

# AI models baked into the image.
# Detection model at /app/models/detection/, InsightFace bundle at /root/.insightface/models/.
# Both paths match MODELS_DETECTION_DIR and MODELS_INSIGHTFACE_DIR env vars.
COPY models/detection/ /app/models/detection/
COPY models/insightface/ /root/.insightface/models/

ENV ATTENDANCE_HOME=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/root/.local/bin:$PATH

# No EXPOSE / HEALTHCHECK — headless worker has no HTTP server.
# Workers' liveness is observable via container logs (docker logs).

CMD ["python", "-m", "runner"]
