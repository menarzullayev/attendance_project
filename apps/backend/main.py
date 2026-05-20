"""FastAPI application entry point.

Run: uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from config.settings import get_settings
from domain.exceptions import DomainError
from infrastructure.logging import setup_logging
from infrastructure.redis import close_redis, get_redis
from presentation.api.v1 import api_v1, realtime_router
from presentation.middleware import AuditMiddleware, SecurityHeadersMiddleware


limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Application lifecycle: startup + shutdown hooks."""
    settings = get_settings()
    setup_logging()
    logger.bind(
        app=settings.APP_NAME,
        version=settings.APP_VERSION,
        env=settings.ENVIRONMENT,
    ).info("application starting")

    # Warm Redis connection
    try:
        await get_redis().ping()
        logger.info("redis ready")
    except Exception:
        logger.exception("redis ping failed on startup")

    yield

    logger.info("application shutting down")
    try:
        await close_redis()
    except Exception:
        logger.exception("redis close failed")


def create_app() -> FastAPI:
    """Build FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Sammu Attendance System",
        description=(
            "Production-grade face recognition attendance platform for "
            "Samarqand Davlat Universiteti (sammu.uz)."
        ),
        version=settings.APP_VERSION,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        openapi_url="/openapi.json" if not settings.is_production else None,
        lifespan=lifespan,
    )

    # ─── Middleware ───
    # Order matters: CORS outermost, then audit, then rate limit
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        allow_headers=["*"],
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(AuditMiddleware)

    # Rate limiting
    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # ─── Exception handlers ───
    @app.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        """Map domain exceptions to 400 by default."""
        return JSONResponse(
            status_code=400,
            content={"detail": str(exc), "code": exc.__class__.__name__},
        )

    # ─── Routers ───
    app.include_router(api_v1)
    app.include_router(realtime_router)

    return app


app = create_app()
