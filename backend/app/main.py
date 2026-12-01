"""FastAPI application factory for Floodline.

Inputs/Outputs: create_app(settings, orchestrator) -> configured FastAPI instance with
security headers, rate/body limits, GZip compression, API routes, and static frontend mount.
Conventions: Same-origin deployment (no wildcard CORS); OpenAPI enabled at /docs.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from backend.app.agents.orchestrator import MissionOrchestrator
from backend.app.api import routes_eval, routes_exports, routes_health, routes_mission
from backend.app.api.security import (
    BodySizeLimitMiddleware,
    RateLimitMiddleware,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
    register_exception_handlers,
)
from backend.app.core.config import Settings, get_settings
from backend.app.core.constants import APP_NAME, APP_VERSION
from backend.app.core.logging import configure_logging

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    *,
    settings: Settings | None = None,
    orchestrator: MissionOrchestrator | None = None,
) -> FastAPI:
    """Create and configure the Floodline FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="Agentic disaster assessment and emergency response decision-support API.",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.state.settings = cfg
    app.state.orchestrator = orchestrator or MissionOrchestrator(settings=cfg)
    app.state.run_semaphore = asyncio.Semaphore(cfg.max_concurrent_runs)

    # Middlewares (outermost added last in Starlette)
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(BodySizeLimitMiddleware, max_body_bytes=cfg.max_body_bytes)
    app.add_middleware(RateLimitMiddleware, rate_limit_per_min=cfg.rate_limit_per_min)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)

    register_exception_handlers(app)

    # Mount API routers
    app.include_router(routes_health.router)
    app.include_router(routes_mission.router)
    app.include_router(routes_exports.router)
    app.include_router(routes_eval.router)

    # Mount built frontend static assets (same-origin) if directory exists and has index.html
    if STATIC_DIR.is_dir() and any(STATIC_DIR.iterdir()):
        app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")

    return app


app = create_app()
