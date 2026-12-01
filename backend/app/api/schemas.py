"""Strict Pydantic API request/response schemas and ID validators.

Inputs/Outputs: All request bodies use StrictModel (extra='forbid') with explicit bounds.
Conventions: run_id must match RUN_ID_REGEX (12-64 lowercase hex chars).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from backend.app.core.compat import StrictModel
from backend.app.core.constants import RUN_ID_REGEX
from backend.app.core.errors import ValidationError

_RUN_ID_PATTERN = re.compile(RUN_ID_REGEX)


def validate_run_id(run_id: str) -> str:
    """Validate that run_id is a safe lowercase hex hash matching RUN_ID_REGEX."""
    if not _RUN_ID_PATTERN.match(run_id):
        raise ValidationError(f"Invalid run_id format: expected hex hash matching {RUN_ID_REGEX}")
    return run_id


class HealthResponse(StrictModel):
    """Liveness response containing no secrets or external dependency state."""

    status: Literal["ok"] = "ok"
    service: str
    version: str


class RunStartRequest(StrictModel):
    """Request body for POST /api/v1/runs."""

    detector_backend: Literal["onnx", "gemini", "reference"] | None = None
    frame_stride: int | None = Field(default=None, ge=1, le=10)
    edge_profile: Literal["cpu", "jetson"] | None = None


class RunStartResponse(StrictModel):
    """Response returned immediately after starting or retrieving a mission run."""

    run_id: str
    status: Literal["queued", "running", "completed", "failed"]
    cached: bool = False


class GeorefEvalRequest(StrictModel):
    """Bounded request body for POST /api/v1/evaluation/georef."""

    seed: int = Field(default=20251201, ge=0, le=2_147_483_647)
    trials: int = Field(default=1000, ge=100, le=5000)
