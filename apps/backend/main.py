"""FastAPI application entry point — single-process, 2-camera deployment.

All background workers (camera grabbers, AI pipeline, Yii2 sync) run as
asyncio tasks inside this process. No Celery, no Redis Pub/Sub.

Run: uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1
"""

from __future__ import annotations

import asyncio
import queue as _queue
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from config.settings import get_settings
from domain.exceptions import DomainError
from infrastructure.logging import setup_logging
from presentation.api.v1 import api_v1
from presentation.middleware import SecurityHeadersMiddleware
from workers.ai_worker import ai_worker_loop
from workers.camera import camera_loop
from workers.enrollment_worker import enrollment_worker_loop


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup: warm connections + launch background workers. Shutdown: clean up."""
    settings = get_settings()
    setup_logging()
    settings.STORAGE_LOCAL_PATH.mkdir(parents=True, exist_ok=True)

    # Suppress ONNX Runtime provider/Memcpy chatter in production logs.
    try:
        import onnxruntime as ort

        ort.set_default_logger_severity(3)  # 3=ERROR, 4=FATAL
    except ImportError:  # pragma: no cover
        pass  # pragma: no cover
    logger.bind(
        app=settings.APP_NAME,
        env=settings.ENVIRONMENT,
        instance=settings.INSTANCE_NAME,
        visit_type=settings.SYNC_DEFAULT_VISIT_TYPE,
    ).info("application starting")

    from infrastructure.migrate import run_migrations

    run_migrations()

    # Shared shutdown signal and frame queue (stdlib queue — no asyncio overhead)
    shutdown = asyncio.Event()
    frame_queue: _queue.Queue = _queue.Queue(maxsize=2)
    loop = asyncio.get_running_loop()

    # RTSP stream writer (enabled via STREAM_ENABLED=true or --stream flag in start.sh)
    stream_writer = None
    if settings.STREAM_ENABLED:
        from infrastructure.stream_writer import RTSPStreamWriter

        stream_writer = RTSPStreamWriter(
            fps=settings.STREAM_FPS,
            bitrate_kbps=settings.STREAM_BITRATE,
            hls_dir=settings.STREAM_HLS_DIR,
        )
        logger.info("HLS streaming enabled", hls_dir=settings.STREAM_HLS_DIR)

    tasks: list[asyncio.Task] = []

    # AI worker runs in a dedicated thread to avoid asyncio scheduling overhead
    ai_thread = threading.Thread(
        target=ai_worker_loop,
        args=(frame_queue, shutdown, loop, stream_writer),
        daemon=True,
        name="ai-worker",
    )
    ai_thread.start()

    # Camera 1 — kirish (entrance)
    tasks.append(
        asyncio.create_task(
            camera_loop(
                camera_id=settings.CAMERA_1_ID,
                source=settings.CAMERA_1_SOURCE,
                mode=settings.CAMERA_1_MODE,
                frame_queue=frame_queue,
                target_fps=settings.TARGET_FPS,
                shutdown=shutdown,
            ),
            name="camera-1",
        )
    )

    # Camera 2 — chiqish (exit), optional
    if settings.CAMERA_2_ENABLED and settings.CAMERA_2_SOURCE:
        tasks.append(
            asyncio.create_task(
                camera_loop(
                    camera_id=settings.CAMERA_2_ID,
                    source=settings.CAMERA_2_SOURCE,
                    mode=settings.CAMERA_2_MODE,
                    frame_queue=frame_queue,
                    target_fps=settings.TARGET_FPS,
                    shutdown=shutdown,
                ),
                name="camera-2",
            )
        )

    # Enrollment worker: pull users + generate embeddings from Yii2 (Master → Edge)
    tasks.append(asyncio.create_task(enrollment_worker_loop(shutdown), name="enrollment-worker"))

    logger.info("all workers started", count=len(tasks))

    yield

    # ─── Shutdown ───
    logger.info("shutting down workers")
    if stream_writer is not None:
        stream_writer.stop()
    shutdown.set()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    ai_thread.join(timeout=5.0)

    logger.info("shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Sammu Attendance System",
        description=("Face recognition attendance platform for Samarqand Davlat Universiteti."),
        version=settings.APP_VERSION,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)

    # CORSMiddleware last → outermost wrapper (handles preflight before any auth)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc), "code": exc.__class__.__name__},
        )

    app.include_router(api_v1)

    return app


app = create_app()
