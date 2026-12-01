"""Health check route (/healthz) for Cloud Run liveness probes.

Inputs/Outputs: GET /healthz -> HealthResponse (no secrets, no external dependencies).
"""

from __future__ import annotations

from fastapi import APIRouter

from backend.app.api.schemas import HealthResponse
from backend.app.core.constants import APP_NAME, APP_VERSION

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=HealthResponse)
async def healthz() -> HealthResponse:
    """Liveness probe endpoint."""
    return HealthResponse(status="ok", service=APP_NAME, version=APP_VERSION)
