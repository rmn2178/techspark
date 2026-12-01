"""Ground-Control Point (GCP) georeferencing accuracy evaluator for real or labelled datasets.

Purpose:
    Evaluate pixel_to_ground() against known WGS84 Ground-Control Points (GCPs)
    provided in a CSV file (pixel coordinates, UAV/gimbal pose, true lat/lon),
    reporting metric error statistics (mean, median, P95, RMSE, max in metres).

Inputs/Outputs:
    - evaluate_gcp_csv(csv_path: Path, camera: CameraIntrinsics) -> dict[str, Any]

Conventions & Units:
    - Errors computed in metres (_m) on a centred metric LocalTangentPlane.
    - Provenance defaults to "real" unless a provenance column specifies otherwise.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.core.constants import TARGET_MEAN_ERROR_M
from backend.app.geo.camera import CameraIntrinsics, UavPose
from backend.app.geo.crs import LocalTangentPlane
from backend.app.geo.georef import pixel_to_ground


def evaluate_gcp_csv(
    csv_path: Path,
    camera: CameraIntrinsics,
    target_mean_error_m: float = TARGET_MEAN_ERROR_M,
) -> dict[str, Any]:
    """Evaluate georeferencing positional error against a CSV of Ground-Control Points."""
    points: list[dict[str, Any]] = []
    errors_m: list[float] = []
    provenance_values: set[str] = set()

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, row in enumerate(reader):
            gcp_id = row.get("gcp_id") or f"GCP-{idx + 1:03d}"
            provenance_values.add(row.get("provenance", "real").strip().lower() or "real")
            pose = UavPose(
                pose_id=row.get("pose_id") or f"gcp-pose-{idx:04d}",
                t_s=float(row.get("t_s", 0.0)),
                frame_index=int(row.get("frame_index", idx)),
                lat_deg=float(row["lat_deg"]),
                lon_deg=float(row["lon_deg"]),
                alt_msl_m=float(row.get("alt_msl_m", float(row["rel_alt_m"]))),
                rel_alt_m=float(row["rel_alt_m"]),
                yaw_deg=float(row.get("yaw_deg", 0.0)),
                pitch_deg=float(row.get("pitch_deg", 0.0)),
                roll_deg=float(row.get("roll_deg", 0.0)),
                gimbal_pitch_deg=float(row.get("gimbal_pitch_deg", -90.0)),
                gimbal_yaw_deg=float(row.get("gimbal_yaw_deg", 0.0)),
                gimbal_roll_deg=float(row.get("gimbal_roll_deg", 0.0)),
            )
            u_px = float(row["u_px"])
            v_px = float(row["v_px"])
            true_lat_deg = float(row["true_lat_deg"])
            true_lon_deg = float(row["true_lon_deg"])

            est = pixel_to_ground(u_px, v_px, pose, camera)
            if est.valid:
                ltp = LocalTangentPlane(true_lat_deg, true_lon_deg)
                err_m = ltp.distance_m(true_lat_deg, true_lon_deg, est.lat_deg, est.lon_deg)
                errors_m.append(err_m)
                points.append(
                    {
                        "gcp_id": gcp_id,
                        "valid": True,
                        "true_lat_deg": true_lat_deg,
                        "true_lon_deg": true_lon_deg,
                        "est_lat_deg": est.lat_deg,
                        "est_lon_deg": est.lon_deg,
                        "error_m": round(err_m, 4),
                    }
                )
            else:
                points.append(
                    {
                        "gcp_id": gcp_id,
                        "valid": False,
                        "reason": est.reason,
                        "true_lat_deg": true_lat_deg,
                        "true_lon_deg": true_lon_deg,
                        "error_m": None,
                    }
                )

    provenance = "simulated" if "simulated" in provenance_values else "real"
    arr = np.asarray(errors_m, dtype=np.float64)

    if arr.size == 0:
        return {
            "provenance": provenance,
            "n_points": len(points),
            "n_valid": 0,
            "target_mean_error_m": float(target_mean_error_m),
            "mean_error_m": None,
            "median_error_m": None,
            "p95_error_m": None,
            "rmse_m": None,
            "max_error_m": None,
            "meets_target": False,
            "points": points,
        }

    mean_m = float(np.mean(arr))
    median_m = float(np.median(arr))
    p95_m = float(np.percentile(arr, 95))
    rmse_m = float(np.sqrt(np.mean(arr ** 2)))
    max_m = float(np.max(arr))

    return {
        "provenance": provenance,
        "n_points": len(points),
        "n_valid": int(arr.size),
        "target_mean_error_m": float(target_mean_error_m),
        "mean_error_m": round(mean_m, 4),
        "median_error_m": round(median_m, 4),
        "p95_error_m": round(p95_m, 4),
        "rmse_m": round(rmse_m, 4),
        "max_error_m": round(max_m, 4),
        "meets_target": bool(mean_m <= target_mean_error_m),
        "points": points,
    }
