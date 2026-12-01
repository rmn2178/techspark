"""Typed data models for UAV object detection, tracking, and georeferencing.

Inputs/Outputs: Pydantic StrictModel definitions shared across perception, edge, agents, and export.
Conventions: Pixel boxes use [x1, y1, x2, y2] in image coordinates; angles in degrees; altitudes in metres.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from backend.app.core.compat import StrictModel

DetectionClass = Literal[
    "person",
    "vehicle",
    "building",
    "flooded_area",
    "damaged_structure",
]


class FrameTelemetry(StrictModel):
    """Per-frame UAV navigation and gimbal telemetry row."""

    t_s: float = Field(..., ge=0.0)
    frame_index: int = Field(..., ge=0)
    lat_deg: float = Field(..., ge=-90.0, le=90.0)
    lon_deg: float = Field(..., ge=-180.0, le=180.0)
    alt_msl_m: float
    rel_alt_m: float = Field(..., gt=0.0)
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    gimbal_pitch_deg: float = -90.0
    gimbal_yaw_deg: float = 0.0
    gimbal_roll_deg: float = 0.0


class RawDetection(StrictModel):
    """Single-frame detector output in pixel coordinates."""

    class_name: str = Field(..., min_length=1, max_length=64)
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox_px: tuple[float, float, float, float]
    frame_index: int = Field(..., ge=0)
    backend: str = Field(default="reference", min_length=1, max_length=32)
    source: str = Field(default="uav_video", min_length=1, max_length=64)

    @property
    def center_px(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.bbox_px
        return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


class TrackedDetection(RawDetection):
    """Detection associated with a persistent multi-frame track identifier."""

    track_id: int = Field(..., ge=1)


class GeorefMetadata(StrictModel):
    """Metadata describing how a detection was projected to WGS84 coordinates."""

    method: str = "pinhole_flat_ground"
    altitude_agl_m: float = Field(..., gt=0.0)
    pose_id: str = Field(..., min_length=1)


class GeorefDetection(StrictModel):
    """Georeferenced, deduplicated detection ready for spatial analysis and export."""

    id: str = Field(..., min_length=1, max_length=64)
    class_name: str = Field(..., min_length=1, max_length=64)
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox_px: tuple[float, float, float, float]
    frame_index: int = Field(..., ge=0)
    video_time_s: float = Field(..., ge=0.0)
    timestamp_utc: str = Field(..., min_length=1)
    source: str = Field(default="uav_video", min_length=1)
    track_id: int = Field(..., ge=1)
    lat_deg: float = Field(..., ge=-90.0, le=90.0)
    lon_deg: float = Field(..., ge=-180.0, le=180.0)
    georef: GeorefMetadata
    severity: str = Field(default="none")
    basis: str = Field(default="uav_detection")
    zone_id: str | None = None
    provenance: Literal["real", "simulated"] = "simulated"
    backend: str = Field(default="reference")
    observation_count: int = Field(default=1, ge=1)
