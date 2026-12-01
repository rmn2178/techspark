"""Georeferencing Monte Carlo accuracy evaluation endpoints (D8).

Inputs/Outputs:
- GET /api/v1/evaluation/georef -> cached default Monte Carlo accuracy report
- POST /api/v1/evaluation/georef -> bounded rerun offloaded to threadpool
Conventions: All results labelled SIMULATED with N, seed, and noise model.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter

from backend.app.api.schemas import GeorefEvalRequest
from backend.app.core.cache import BoundedCache
from backend.app.eval.georef_montecarlo import run_monte_carlo

router = APIRouter(prefix="/api/v1/evaluation", tags=["evaluation"])

_EVAL_CACHE: BoundedCache[dict[str, Any]] = BoundedCache(max_items=8)


def _get_or_compute(seed: int | None = None, trials: int | None = None) -> dict[str, Any]:
    key = f"{seed}:{trials}"
    cached = _EVAL_CACHE.get(key)
    if cached is not None:
        return cached
    report = run_monte_carlo(seed=seed, trials_per_condition=trials)
    _EVAL_CACHE.set(key, report)
    return report


@router.get("/georef")
async def get_georef_evaluation() -> dict[str, Any]:
    """Return cached Monte Carlo georeferencing accuracy report."""
    return await asyncio.to_thread(_get_or_compute, None, None)


@router.post("/georef")
async def rerun_georef_evaluation(payload: GeorefEvalRequest) -> dict[str, Any]:
    """Re-run Monte Carlo georeferencing accuracy evaluation with bounded seed and trials."""
    return await asyncio.to_thread(_get_or_compute, payload.seed, payload.trials)
