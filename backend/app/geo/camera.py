"""Camera intrinsics and UAV pose models and loaders.

Purpose:
    Define strict Pydantic schemas for pinhole camera intrinsics (with OpenCV
    Brown-Conrady distortion) and per-frame UAV + gimbal telemetry poses, plus
    loaders for camera.json and telemetry.csv.

Inputs/Outputs:
    - CameraIntrinsics: validated intrinsics with K matrix and dist_coeffs vector.
    - UavPose: validated UAV position and attitude + gimbal orientation.
    - load_camera(path: Path) -> CameraIntrinsics
    - load_telemetry(path: Path) -> list[UavPose]

Conventions & Units:
    - Pixel dimensions and focal lengths in pixels (_px).
    - Coordinates in WGS84 degrees (_deg), altitudes in metres (_m).
    - Angles in degrees (_deg); timestamps in seconds (_s).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from pydantic import Field

from backend.app.core.compat import StrictModel, model_from_dict


class CameraIntrinsics(StrictModel):
    """Pinhole camera intrinsic parameters with optional OpenCV distortion coefficients."""

    width_px: int = Field(..., gt=0)
    height_px: int = Field(..., gt=0)
    fx: float = Field(..., gt=0.0)
    fy: float = Field(..., gt=0.0)
    cx: float
    cy: float
    dist_coeffs: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0, 0.0])

    @property
    def camera_matrix(self) -> np.ndarray:
        """Return 3x3 float64 pinhole camera matrix K."""
        return np.array(
            [
                [self.fx, 0.0, self.cx],
                [0.0, self.fy, self.cy],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    @property
    def dist_array(self) -> np.ndarray:
        """Return float64 distortion coefficient vector (k1, k2, p1, p2[, k3])."""
        return np.asarray(self.dist_coeffs, dtype=np.float64)


class UavPose(StrictModel):
    """Single UAV + gimbal telemetry pose for one video frame."""

    pose_id: str
    t_s: float = Field(..., ge=0.0)
    frame_index: int = Field(..., ge=0)
    lat_deg: float = Field(..., ge=-90.0, le=90.0)
    lon_deg: float = Field(..., ge=-180.0, le=180.0)
    alt_msl_m: float
    rel_alt_m: float = Field(..., gt=0.0)
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    gimbal_pitch_deg: float = -90.0
    gimbal_yaw_deg: float = 0.0
    gimbal_roll_deg: float = 0.0


def load_camera(path: Path) -> CameraIntrinsics:
    """Load and validate CameraIntrinsics from a camera.json file."""
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    payload = {
        "width_px": int(raw["width_px"]),
        "height_px": int(raw["height_px"]),
        "fx": float(raw["fx"]),
        "fy": float(raw["fy"]),
        "cx": float(raw["cx"]),
        "cy": float(raw["cy"]),
        "dist_coeffs": [float(v) for v in raw.get("dist_coeffs", [0.0, 0.0, 0.0, 0.0, 0.0])],
    }
    return model_from_dict(CameraIntrinsics, payload)


def load_telemetry(path: Path) -> list[UavPose]:
    """Load and validate per-frame UavPose records from telemetry.csv."""
    poses: list[UavPose] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader):
            frame_idx = int(row["frame_index"])
            pose_id = row.get("pose_id") or f"pose-{frame_idx:04d}"
            payload = {
                "pose_id": pose_id,
                "t_s": float(row["t_s"]),
                "frame_index": frame_idx,
                "lat_deg": float(row["lat_deg"]),
                "lon_deg": float(row["lon_deg"]),
                "alt_msl_m": float(row["alt_msl_m"]),
                "rel_alt_m": float(row["rel_alt_m"]),
                "yaw_deg": float(row["yaw_deg"]),
                "pitch_deg": float(row["pitch_deg"]),
                "roll_deg": float(row["roll_deg"]),
                "gimbal_pitch_deg": float(row.get("gimbal_pitch_deg", -90.0)),
                "gimbal_yaw_deg": float(row.get("gimbal_yaw_deg", 0.0)),
                "gimbal_roll_deg": float(row.get("gimbal_roll_deg", 0.0)),
            }
            poses.append(model_from_dict(UavPose, payload))
            _ = idx
    return poses
