# ─── Stage 1: wheels ────────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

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
FROM python:3.12-slim

# libglib2.0-0: OpenCV; libgomp1: ONNXRuntime multi-threading
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /root/.local /root/.local

WORKDIR /app
COPY apps/backend/ .

# AI models baked into the image — downloaded from GitHub Release in CI.
# Detection model at /app/models/detection/, InsightFace bundle at /root/.insightface/models/.
# Both paths match MODELS_DETECTION_DIR and MODELS_INSIGHTFACE_DIR env vars.
COPY models/detection/ /app/models/detection/
COPY models/insightface/ /root/.insightface/models/

ENV ATTENDANCE_HOME=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/root/.local/bin:$PATH

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
