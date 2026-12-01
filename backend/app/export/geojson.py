"""RFC 7946 GeoJSON exporter and schema loader for Floodline detections and plans.

Inputs/Outputs:
- detections_to_geojson(detections, run_id, provenance, backend) -> RFC 7946 FeatureCollection dict
- load_schema(schema_name) -> parsed JSON Schema dict from export/schemas/
Conventions: Strictly [lon_deg, lat_deg] coordinate order per RFC 7946.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from backend.app.perception.types import GeorefDetection

SCHEMAS_DIR = Path(__file__).resolve().parent / "schemas"
ALLOWED_SCHEMAS = frozenset({"detections.schema.json", "plan.schema.json"})


def load_schema(schema_name: str) -> dict[str, Any]:
    """Load an allowlisted JSON Schema file safely (no path traversal)."""
    if schema_name not in ALLOWED_SCHEMAS:
        raise ValueError(f"Unknown schema: {schema_name}")
    path = (SCHEMAS_DIR / schema_name).resolve()
    if path.parent != SCHEMAS_DIR.resolve():
        raise ValueError("Invalid schema path")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def detections_to_geojson(
    detections: Sequence[GeorefDetection],
    *,
    run_id: str,
    provenance: str = "simulated",
    backend: str = "reference",
) -> dict[str, Any]:
    """Convert georeferenced detections into an RFC 7946 FeatureCollection ([lon, lat])."""
    features: list[dict[str, Any]] = []
    for det in detections:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(float(det.lon_deg), 7), round(float(det.lat_deg), 7)],
                },
                "properties": {
                    "id": det.id,
                    "class": det.class_name,
                    "confidence": round(float(det.confidence), 4),
                    "bbox_px": [round(float(v), 2) for v in det.bbox_px],
                    "frame_index": int(det.frame_index),
                    "video_time_s": round(float(det.video_time_s), 3),
                    "timestamp_utc": det.timestamp_utc,
                    "source": det.source,
                    "track_id": int(det.track_id),
                    "georef": {
                        "method": det.georef.method,
                        "altitude_agl_m": round(float(det.georef.altitude_agl_m), 2),
                        "pose_id": det.georef.pose_id,
                    },
                    "severity": det.severity,
                    "basis": det.basis,
                    "zone_id": det.zone_id,
                    "provenance": det.provenance,
                    "backend": det.backend,
                    "observation_count": int(det.observation_count),
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "properties": {
            "run_id": run_id,
            "provenance": provenance,
            "backend": backend,
            "count": len(features),
        },
        "features": features,
    }
