"""FastAPI application entry point — single-process, 2-camera deployment.

All background workers (camera grabbers, AI pipeline, Yii2 sync) run as
asyncio tasks inside this process. No Celery, no Redis Pub/Sub.

Run: uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from config.settings import get_settings
from domain.exceptions import DomainError
from infrastructure.logging import setup_logging
from infrastructure.redis import close_redis, get_redis
from presentation.api.v1 import api_v1, realtime_router
from presentation.middleware import AuditMiddleware, SecurityHeadersMiddleware
from presentation.ratelimit import limiter
from workers.ai_worker import ai_worker_loop
from workers.camera import camera_loop
from workers.sync_worker import sync_worker_loop


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup: warm connections + launch background workers. Shutdown: clean up."""
    settings = get_settings()
    setup_logging()
    logger.bind(
        app=settings.APP_NAME,
        env=settings.ENVIRONMENT,
    ).info("application starting")

    # Redis — used only for refresh-token store
    try:
        await get_redis().ping()
        logger.info("redis ready")
    except Exception:
        logger.warning("redis unavailable — refresh-token revocation disabled")

    # Shared shutdown signal and frame queue
    shutdown = asyncio.Event()
    frame_queue: asyncio.Queue = asyncio.Queue(maxsize=50)

    tasks: list[asyncio.Task] = []

    # AI worker (GPU/CPU inference, ThreadPoolExecutor)
    tasks.append(asyncio.create_task(
        ai_worker_loop(frame_queue, shutdown), name="ai-worker"
    ))

    # Camera 1 — kirish (entrance)
    tasks.append(asyncio.create_task(
        camera_loop(
            camera_id=settings.CAMERA_1_ID,
            source=settings.CAMERA_1_SOURCE,
            mode=settings.CAMERA_1_MODE,
            frame_queue=frame_queue,
            target_fps=settings.TARGET_FPS,
            shutdown=shutdown,
        ),
        name="camera-1",
    ))

    # Camera 2 — chiqish (exit), optional
    if settings.CAMERA_2_ENABLED and settings.CAMERA_2_SOURCE:
        tasks.append(asyncio.create_task(
            camera_loop(
                camera_id=settings.CAMERA_2_ID,
                source=settings.CAMERA_2_SOURCE,
                mode=settings.CAMERA_2_MODE,
                frame_queue=frame_queue,
                target_fps=settings.TARGET_FPS,
                shutdown=shutdown,
            ),
            name="camera-2",
        ))

    # Periodic Yii2 sync worker
    tasks.append(asyncio.create_task(
        sync_worker_loop(shutdown), name="sync-worker"
    ))

    logger.info("all workers started", count=len(tasks))

    yield

    # ─── Shutdown ───
    logger.info("shutting down workers")
    shutdown.set()
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    try:
        await close_redis()
    except Exception:
        pass
    logger.info("shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Sammu Attendance System",
        description=(
            "Face recognition attendance platform for Samarqand Davlat Universiteti."
        ),
        version=settings.APP_VERSION,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    app.add_middleware(AuditMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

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
    app.include_router(realtime_router)

    return app


app = create_app()
