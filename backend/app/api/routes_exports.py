"""Export and media streaming endpoints (GeoJSON, CSV, H.264 Range MP4, WebVTT, JSON Schemas).

Inputs/Outputs:
- GET /api/v1/runs/{run_id}/detections.geojson
- GET /api/v1/runs/{run_id}/detections.csv
- GET /api/v1/runs/{run_id}/video.mp4 (HTTP Range 206 supported)
- GET /api/v1/runs/{run_id}/captions.vtt
- GET /api/v1/schemas/{schema_name} (path-traversal safe allowlist)
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from backend.app.agents.orchestrator import MissionOrchestrator, MissionRunBundle
from backend.app.api.schemas import validate_run_id
from backend.app.core.errors import NotFoundError
from backend.app.export.geojson import ALLOWED_SCHEMAS, load_schema

router = APIRouter(prefix="/api/v1", tags=["exports"])

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _get_bundle(request: Request, run_id: str) -> MissionRunBundle:
    valid_id = validate_run_id(run_id)
    orchestrator: MissionOrchestrator = request.app.state.orchestrator
    bundle = orchestrator.get_cached(valid_id)
    if bundle is None:
        # Stateless recomputation on cache miss if default run_id matches
        default_id = orchestrator.compute_run_id()
        if valid_id == default_id:
            bundle = orchestrator.run_mission()
        else:
            raise NotFoundError(f"Mission run '{valid_id}' not found.")
    return bundle


@router.get("/runs/{run_id}/detections.geojson")
async def export_detections_geojson(request: Request, run_id: str) -> JSONResponse:
    """Download georeferenced detections as RFC 7946 GeoJSON FeatureCollection."""
    bundle = _get_bundle(request, run_id)
    return JSONResponse(
        content=bundle.detections_geojson,
        media_type="application/geo+json",
        headers={"Content-Disposition": f'inline; filename="detections-{bundle.run_id}.geojson"'},
    )


@router.get("/runs/{run_id}/detections.csv")
async def export_detections_csv(request: Request, run_id: str) -> PlainTextResponse:
    """Download georeferenced detections as formula-safe CSV."""
    bundle = _get_bundle(request, run_id)
    return PlainTextResponse(
        content=bundle.detections_csv,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="detections-{bundle.run_id}.csv"'},
    )


@router.get("/runs/{run_id}/captions.vtt")
async def export_captions_vtt(request: Request, run_id: str) -> PlainTextResponse:
    """Serve WebVTT accessible caption track for the annotated mission video."""
    bundle = _get_bundle(request, run_id)
    return PlainTextResponse(
        content=bundle.captions_vtt,
        media_type="text/vtt; charset=utf-8",
    )


@router.get("/runs/{run_id}/video.mp4")
async def stream_annotated_video(request: Request, run_id: str) -> Response:
    """Serve annotated H.264 MP4 with HTTP Range (206 Partial Content) support."""
    bundle = _get_bundle(request, run_id)
    video_path: Path | None = bundle.annotated_video_path
    if video_path is None or not video_path.is_file():
        raise NotFoundError("Annotated video is not available for this run.")

    data = video_path.read_bytes()
    total_len = len(data)
    range_header = request.headers.get("range", "").strip()

    if range_header:
        match = _RANGE_RE.match(range_header)
        if not match:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{total_len}", "Accept-Ranges": "bytes"},
            )
        start_str, end_str = match.group(1), match.group(2)
        if start_str == "" and end_str == "":
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{total_len}", "Accept-Ranges": "bytes"},
            )
        if start_str == "":
            suffix_len = int(end_str)
            start = max(0, total_len - suffix_len)
            end = total_len - 1
        else:
            start = int(start_str)
            end = int(end_str) if end_str else total_len - 1
        if start >= total_len or end < start:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{total_len}", "Accept-Ranges": "bytes"},
            )
        end = min(end, total_len - 1)
        chunk = data[start : end + 1]
        return Response(
            content=chunk,
            status_code=206,
            media_type="video/mp4",
            headers={
                "Content-Range": f"bytes {start}-{end}/{total_len}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(chunk)),
                "Cache-Control": "public, max-age=300",
            },
        )

    return Response(
        content=data,
        status_code=200,
        media_type="video/mp4",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(total_len),
            "Cache-Control": "public, max-age=300",
        },
    )


@router.get("/schemas/{schema_name}")
async def get_export_schema(schema_name: str) -> dict[str, Any]:
    """Serve allowlisted JSON Schema files without any path-traversal surface."""
    if schema_name not in ALLOWED_SCHEMAS:
        raise NotFoundError(f"Schema '{schema_name}' not found.")
    return load_schema(schema_name)
