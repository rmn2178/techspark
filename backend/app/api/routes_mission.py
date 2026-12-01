"""Mission metadata, run execution, layers, priority zones, plan, trace, and SITREP routes.

Inputs/Outputs:
- GET /api/v1/mission
- POST /api/v1/runs (threadpool offloaded + concurrency semaphore -> 429 on saturation)
- GET /api/v1/runs/{run_id}, /layers, /zones, /plan, /trace
- GET /sitrep (print-optimised HTML or JSON)
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from backend.app.agents.orchestrator import MissionOrchestrator, MissionRunBundle
from backend.app.api.schemas import RunStartRequest, RunStartResponse, validate_run_id
from backend.app.api.security import SECURITY_HEADERS, get_request_id
from backend.app.core.compat import model_to_dict
from backend.app.core.config import Settings
from backend.app.core.errors import NotFoundError, error_envelope
from backend.app.export.sitrep import build_sitrep_data, render_sitrep_html

router = APIRouter(tags=["mission"])


def _resolve_bundle(request: Request, run_id: str) -> MissionRunBundle:
    valid_id = validate_run_id(run_id)
    orchestrator: MissionOrchestrator = request.app.state.orchestrator
    bundle = orchestrator.get_cached(valid_id)
    if bundle is None:
        if valid_id == orchestrator.compute_run_id():
            bundle = orchestrator.run_mission()
        else:
            raise NotFoundError(f"Mission run '{valid_id}' not found.")
    return bundle


@router.get("/api/v1/mission")
async def get_mission_metadata(request: Request) -> dict[str, Any]:
    """Return demo mission metadata, provenance, timestamps, and runtime mode."""
    settings: Settings = request.app.state.settings
    demo_dir = settings.demo_data_dir
    sat_meta = json.loads((demo_dir / "satellite" / "metadata.json").read_text(encoding="utf-8"))
    aoi = json.loads((demo_dir / "aoi.geojson").read_text(encoding="utf-8"))
    return {
        "mission_id": "adyar-flood-demo",
        "name": aoi.get("properties", {}).get("scenario", "Adyar Sector Flood (Simulated)"),
        "provenance": sat_meta.get("provenance", "simulated"),
        "before_timestamp_utc": sat_meta.get("before_timestamp_utc", ""),
        "after_timestamp_utc": sat_meta.get("after_timestamp_utc", ""),
        "sensor": sat_meta.get("sensor", ""),
        "detector_backend": settings.detector_backend,
        "edge_profile": settings.edge_profile,
        "llm_mode": "gemini" if settings.has_gemini_key else "template",
        "degraded_no_gemini_key": not settings.has_gemini_key,
    }


@router.post("/api/v1/runs", response_model=RunStartResponse)
async def start_mission_run(
    request: Request,
    payload: RunStartRequest | None = None,
) -> Any:
    """Start or fetch a content-hashed mission run off the asyncio event loop."""
    req = payload or RunStartRequest()
    orchestrator: MissionOrchestrator = request.app.state.orchestrator
    semaphore: asyncio.Semaphore = request.app.state.run_semaphore

    run_id = orchestrator.compute_run_id(
        detector_backend=req.detector_backend,
        frame_stride=req.frame_stride,
        edge_profile=req.edge_profile,
    )
    if orchestrator.get_cached(run_id) is not None:
        return RunStartResponse(run_id=run_id, status="completed", cached=True)

    # Bound concurrent CPU runs; return 429 with Retry-After when saturated
    if semaphore.locked():
        req_id = get_request_id(request)
        return JSONResponse(
            status_code=429,
            content=error_envelope(
                "CONCURRENCY_LIMIT",
                "Maximum concurrent mission runs reached. Retry shortly.",
                req_id,
            ),
            headers={"Retry-After": "3", "X-Request-ID": req_id, **SECURITY_HEADERS},
        )

    async with semaphore:
        bundle = await asyncio.to_thread(
            orchestrator.run_mission,
            detector_backend=req.detector_backend,
            frame_stride=req.frame_stride,
            edge_profile=req.edge_profile,
        )
    return RunStartResponse(run_id=bundle.run_id, status="completed", cached=False)


@router.get("/api/v1/runs/{run_id}")
async def get_run_status(request: Request, run_id: str) -> dict[str, Any]:
    """Return run status, counts, and per-stage progress summary."""
    bundle = _resolve_bundle(request, run_id)
    st = bundle.state
    return {
        "run_id": bundle.run_id,
        "status": "completed",
        "mission_name": st.mission_name,
        "provenance": st.provenance,
        "detector_backend": st.detector_backend,
        "llm_mode": st.llm_mode,
        "rationale_source": st.rationale_source,
        "frames_processed": st.frames_processed,
        "merged_detections": len(st.detections),
        "flood_area_m2": st.flood_area_m2,
        "blocked_roads_count": len(st.blocked_road_ids),
        "cutoff_buildings_count": len(st.cutoff_building_ids),
        "zones_count": len(st.zones),
        "assignments_count": len(st.assignments),
        "verifier_passed": bool(st.verifier_report.passed) if st.verifier_report else False,
        "stages": [
            {
                "agent_name": entry.agent_name,
                "status": entry.status,
                "mode": entry.mode,
                "duration_ms": entry.duration_ms,
            }
            for entry in st.trace
        ],
    }


@router.get("/api/v1/runs/{run_id}/layers")
async def get_run_layers(request: Request, run_id: str) -> dict[str, Any]:
    """Return bundled GeoJSON map layers (AOI, flood polygons, buildings, roads, facilities)."""
    bundle = _resolve_bundle(request, run_id)
    return bundle.layers_geojson


@router.get("/api/v1/runs/{run_id}/zones")
async def get_run_zones(request: Request, run_id: str) -> dict[str, Any]:
    """Return ranked priority zones with per-factor score contributions and assumptions."""
    bundle = _resolve_bundle(request, run_id)
    return {
        "run_id": bundle.run_id,
        "provenance": bundle.state.provenance,
        "assumptions": bundle.state.assumptions,
        "zones": bundle.state.zones,
    }


@router.get("/api/v1/runs/{run_id}/plan")
async def get_run_plan(request: Request, run_id: str) -> dict[str, Any]:
    """Return verified resource assignments, routes, ETAs, rationales, and constraint checks."""
    bundle = _resolve_bundle(request, run_id)
    vr = bundle.state.verifier_report
    return {
        "run_id": bundle.run_id,
        "provenance": bundle.state.provenance,
        "rationale_source": bundle.state.rationale_source,
        "verifier_passed": bool(vr.passed) if vr else False,
        "checks": [model_to_dict(c) for c in vr.checks] if vr else [],
        "assignments": bundle.state.assignments,
    }


@router.get("/api/v1/runs/{run_id}/trace")
async def get_run_trace(request: Request, run_id: str) -> dict[str, Any]:
    """Return immutable 6-agent execution ledger for the mission run."""
    bundle = _resolve_bundle(request, run_id)
    return {
        "run_id": bundle.run_id,
        "provenance": bundle.state.provenance,
        "visual_summary": bundle.state.visual_summary,
        "visual_summary_source": bundle.state.visual_summary_source,
        "rationale_source": bundle.state.rationale_source,
        "trace": [model_to_dict(entry) for entry in bundle.state.trace],
    }


@router.get("/sitrep")
async def get_sitrep(
    request: Request,
    run_id: str | None = Query(default=None),
    format: str = Query(default="html"),
) -> Any:
    """Serve print-optimised one-page SITREP (HTML by default, or JSON via ?format=json)."""
    orchestrator: MissionOrchestrator = request.app.state.orchestrator
    target_id = validate_run_id(run_id) if run_id else orchestrator.compute_run_id()
    bundle = orchestrator.get_cached(target_id)
    if bundle is None:
        bundle = await asyncio.to_thread(orchestrator.run_mission)
    if format.lower() == "json" or "application/json" in request.headers.get("accept", ""):
        return build_sitrep_data(bundle.state)
    return HTMLResponse(content=render_sitrep_html(bundle.state))
