# ─── Stage 1: wheels ────────────────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

# CPU onnxruntime by default.
# GPU build: docker build --build-arg ONNX_PKG="onnxruntime-gpu==1.20.1" .
ARG ONNX_PKG="onnxruntime==1.20.1"

RUN pip install --no-cache-dir --user \
        fastapi==0.115.6 \
        "uvicorn[standard]==0.32.1" \
        pydantic==2.10.3 \
        pydantic-settings==2.7.0 \
        sqlalchemy==2.0.36 \
        alembic==1.14.0 \
        aiosqlite==0.20.0 \
        loguru==0.7.3 \
        "httpx[http2]==0.28.1" \
        numpy==1.26.4 \
        opencv-python-headless==4.10.0.84 \
        insightface==0.7.3 \
        python-multipart==0.0.20 \
        "${ONNX_PKG}"

# ─── Stage 2: runtime ───────────────────────────────────────────────────────────
# bookworm (Debian 12) is pinned explicitly:
#   - trixie (Debian 13) rejects NVIDIA repo's SHA1-signed keyring
#   - bookworm has the looser GnuPG policy needed for the cuda-keyring package
FROM python:3.12-slim-bookworm

ARG ONNX_PKG="onnxruntime==1.20.1"

# libglib2.0-0: OpenCV; libgomp1: ONNXRuntime multi-threading
# gstreamer stack: used only when --stream is passed
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
        gstreamer1.0-tools \
        gstreamer1.0-plugins-base \
        gstreamer1.0-plugins-good \
        gstreamer1.0-plugins-bad \
        gstreamer1.0-plugins-ugly \
    && rm -rf /var/lib/apt/lists/*

# cuDNN 9 + CUDA compute libs for onnxruntime-gpu (skipped on CPU build).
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

# mediamtx — lightweight RTSP server (only active when STREAM_ENABLED=true)
ARG MEDIAMTX_VERSION=1.9.1
RUN apt-get update && apt-get install -y --no-install-recommends wget \
    && wget -qO /tmp/mediamtx.tar.gz \
       "https://github.com/bluenviron/mediamtx/releases/download/v${MEDIAMTX_VERSION}/mediamtx_v${MEDIAMTX_VERSION}_linux_amd64.tar.gz" \
    && tar -xzf /tmp/mediamtx.tar.gz -C /usr/local/bin mediamtx \
    && rm /tmp/mediamtx.tar.gz \
    && apt-get purge -y --auto-remove wget \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /root/.local /root/.local

WORKDIR /app
COPY apps/backend/ .
COPY start.sh /app/start.sh
COPY mediamtx.yml /app/mediamtx.yml
RUN chmod +x /app/start.sh

# AI models baked into the image — downloaded from GitHub Release in CI.
# Detection model at /app/models/detection/, InsightFace bundle at /root/.insightface/models/.
# Both paths match MODELS_DETECTION_DIR and MODELS_INSIGHTFACE_DIR env vars.
COPY models/detection/ /app/models/detection/
COPY models/insightface/ /root/.insightface/models/

ENV ATTENDANCE_HOME=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/root/.local/bin:$PATH

EXPOSE 8000 8554

HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["/app/start.sh"]
