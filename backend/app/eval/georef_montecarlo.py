"""Monte Carlo georeferencing accuracy evaluation against the 10 m target (D8).

Purpose:
    Evaluate pixel-to-ground georeferencing positional error across a grid of
    UAV altitudes (AGL) and off-nadir gimbal angles under a documented 1-sigma
    Gaussian sensor noise model loaded from configs/evaluation.yaml.

Inputs/Outputs:
    - run_monte_carlo(seed=None, trials_per_condition=None) -> dict[str, Any]
      Returns condition-level metrics (mean, median, P95, RMSE, max in metres),
      SVG-ready empirical CDF points per condition, exact noise model, and a
      top-level verdict. Always labelled provenance="simulated".

Conventions & Units:
    - All positional errors in metres (_m), computed on a metric LocalTangentPlane.
    - Off-nadir angle 0 deg corresponds to gimbal_pitch_deg = -90 deg (nadir);
      off-nadir angle alpha deg corresponds to gimbal_pitch_deg = -90 + alpha deg.
    - Never presents simulated results as field measurements.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from backend.app.core.config import load_yaml_config
from backend.app.core.constants import TARGET_MEAN_ERROR_M
from backend.app.geo.camera import CameraIntrinsics, UavPose
from backend.app.geo.crs import LocalTangentPlane
from backend.app.geo.georef import (
    R_BC0,
    pixel_to_ground,
    rotation_camera_to_ned,
)

# Default reference origin matching the demo scenario (Adyar Basin, Chennai)
DEFAULT_ORIGIN_LAT_DEG = 13.0050
DEFAULT_ORIGIN_LON_DEG = 80.2450


def _default_camera() -> CameraIntrinsics:
    return CameraIntrinsics(
        width_px=640,
        height_px=360,
        fx=560.0,
        fy=560.0,
        cx=320.0,
        cy=180.0,
        dist_coeffs=[0.0, 0.0, 0.0, 0.0, 0.0],
    )


def _rot_x_batch(angles_deg: np.ndarray) -> np.ndarray:
    rad = np.deg2rad(angles_deg)
    c, s = np.cos(rad), np.sin(rad)
    n = len(rad)
    out = np.zeros((n, 3, 3), dtype=np.float64)
    out[:, 0, 0] = 1.0
    out[:, 1, 1] = c
    out[:, 1, 2] = -s
    out[:, 2, 1] = s
    out[:, 2, 2] = c
    return out


def _rot_y_batch(angles_deg: np.ndarray) -> np.ndarray:
    rad = np.deg2rad(angles_deg)
    c, s = np.cos(rad), np.sin(rad)
    n = len(rad)
    out = np.zeros((n, 3, 3), dtype=np.float64)
    out[:, 0, 0] = c
    out[:, 0, 2] = s
    out[:, 1, 1] = 1.0
    out[:, 2, 0] = -s
    out[:, 2, 2] = c
    return out


def _rot_z_batch(angles_deg: np.ndarray) -> np.ndarray:
    rad = np.deg2rad(angles_deg)
    c, s = np.cos(rad), np.sin(rad)
    n = len(rad)
    out = np.zeros((n, 3, 3), dtype=np.float64)
    out[:, 0, 0] = c
    out[:, 0, 1] = -s
    out[:, 1, 0] = s
    out[:, 1, 1] = c
    out[:, 2, 2] = 1.0
    return out


def _compute_cdf_points(errors_m: np.ndarray, num_points: int = 25) -> list[dict[str, float]]:
    """Generate SVG-ready (error_m, cdf) points from sorted positional errors."""
    if errors_m.size == 0:
        return []
    probs = np.linspace(0.0, 1.0, num_points)
    quantiles = np.quantile(errors_m, probs)
    return [
        {"error_m": round(float(q), 3), "cdf": round(float(p), 4)}
        for q, p in zip(quantiles, probs, strict=False)
    ]


def _simulate_condition(
    altitude_agl_m: float,
    off_nadir_deg: float,
    trials: int,
    noise_model: dict[str, float],
    camera: CameraIntrinsics,
    rng: np.random.Generator,
    target_mean_error_m: float,
) -> dict[str, Any]:
    """Run vectorised Monte Carlo trials for one (altitude_agl_m, off_nadir_deg) condition."""
    gimbal_pitch_deg = -90.0 + float(off_nadir_deg)

    # Nominal noiseless pose & ground truth target at principal point (cx, cy)
    nominal_pose = UavPose(
        pose_id=f"mc-{int(altitude_agl_m)}m-{int(off_nadir_deg)}deg",
        t_s=0.0,
        frame_index=0,
        lat_deg=DEFAULT_ORIGIN_LAT_DEG,
        lon_deg=DEFAULT_ORIGIN_LON_DEG,
        alt_msl_m=altitude_agl_m + 12.0,
        rel_alt_m=altitude_agl_m,
        yaw_deg=0.0,
        pitch_deg=0.0,
        roll_deg=0.0,
        gimbal_pitch_deg=gimbal_pitch_deg,
        gimbal_yaw_deg=0.0,
        gimbal_roll_deg=0.0,
    )
    nominal_ground = pixel_to_ground(camera.cx, camera.cy, nominal_pose, camera)
    true_east_m = nominal_ground.east_m
    true_north_m = nominal_ground.north_m

    # Noise standard deviations
    gnss_h_sigma = float(noise_model["gnss_horizontal_sigma_m"])
    gnss_v_sigma = float(noise_model["gnss_vertical_sigma_m"])
    agl_sigma = float(noise_model["agl_altitude_sigma_m"])
    yaw_sigma = float(noise_model["yaw_sigma_deg"])
    pitch_sigma = float(noise_model["pitch_sigma_deg"])
    roll_sigma = float(noise_model["roll_sigma_deg"])
    px_sigma = float(noise_model["pixel_sigma_px"])

    # Horizontal GNSS noise split isotropically across East and North (1-sigma radial RMS = gnss_h_sigma)
    axis_h_sigma = gnss_h_sigma / math.sqrt(2.0)
    err_east_uav = rng.normal(0.0, axis_h_sigma, size=trials)
    err_north_uav = rng.normal(0.0, axis_h_sigma, size=trials)

    # Effective height-above-ground error combines AGL sensor + vertical GNSS/datum uncertainty
    err_h_agl = rng.normal(0.0, agl_sigma, size=trials) + rng.normal(0.0, gnss_v_sigma, size=trials)
    h_agl_noisy = np.maximum(1.0, altitude_agl_m + err_h_agl)

    # Attitude noise
    yaw_noisy = rng.normal(0.0, yaw_sigma, size=trials)
    pitch_noisy = rng.normal(0.0, pitch_sigma, size=trials)
    roll_noisy = rng.normal(0.0, roll_sigma, size=trials)

    # Pixel centre detection noise
    u_noisy = camera.cx + rng.normal(0.0, px_sigma, size=trials)
    v_noisy = camera.cy + rng.normal(0.0, px_sigma, size=trials)

    x_norm = (u_noisy - camera.cx) / camera.fx
    y_norm = (v_noisy - camera.cy) / camera.fy
    rays_c = np.column_stack((x_norm, y_norm, np.ones(trials, dtype=np.float64)))  # (N, 3)

    # Camera-to-body rotation is fixed for the gimbal pitch; body-to-NED varies per trial
    r_bc = rotation_camera_to_ned(nominal_pose)  # since nominal yaw=pitch=roll=0, R_nc == R_bc
    rays_b = rays_c @ r_bc.T  # (N, 3)

    r_nb = _rot_z_batch(yaw_noisy) @ _rot_y_batch(pitch_noisy) @ _rot_x_batch(roll_noisy)
    rays_ned = np.einsum("nij,nj->ni", r_nb, rays_b)

    d_north = rays_ned[:, 0]
    d_east = rays_ned[:, 1]
    d_down = rays_ned[:, 2]

    valid = d_down > 1e-3
    t = h_agl_noisy[valid] / d_down[valid]
    est_north_m = err_north_uav[valid] + t * d_north[valid]
    est_east_m = err_east_uav[valid] + t * d_east[valid]

    errors_m = np.hypot(est_east_m - true_east_m, est_north_m - true_north_m)

    mean_m = float(np.mean(errors_m))
    median_m = float(np.median(errors_m))
    p95_m = float(np.percentile(errors_m, 95))
    rmse_m = float(np.sqrt(np.mean(errors_m ** 2)))
    max_m = float(np.max(errors_m))

    return {
        "condition_id": f"alt{int(altitude_agl_m)}_off{int(off_nadir_deg)}",
        "altitude_agl_m": float(altitude_agl_m),
        "off_nadir_deg": float(off_nadir_deg),
        "gimbal_pitch_deg": float(gimbal_pitch_deg),
        "trials": int(trials),
        "valid_trials": int(np.sum(valid)),
        "mean_error_m": round(mean_m, 3),
        "median_error_m": round(median_m, 3),
        "p95_error_m": round(p95_m, 3),
        "rmse_m": round(rmse_m, 3),
        "max_error_m": round(max_m, 3),
        "meets_target": bool(mean_m <= target_mean_error_m),
        "cdf_points": _compute_cdf_points(errors_m),
    }


def run_monte_carlo(
    seed: int | None = None,
    trials_per_condition: int | None = None,
    camera: CameraIntrinsics | None = None,
) -> dict[str, Any]:
    """Run the full Monte Carlo georeferencing accuracy grid from configs/evaluation.yaml."""
    cfg = load_yaml_config("evaluation.yaml")
    used_seed = int(cfg["seed"]) if seed is None else int(seed)
    used_trials = (
        int(cfg["trials_per_condition"])
        if trials_per_condition is None
        else int(trials_per_condition)
    )
    if used_trials < 1:
        raise ValueError("trials_per_condition must be >= 1")

    target_m = float(cfg.get("target_mean_error_m", TARGET_MEAN_ERROR_M))
    altitudes: list[float] = [float(a) for a in cfg["grid"]["altitudes_agl_m"]]
    off_nadirs: list[float] = [float(o) for o in cfg["grid"]["off_nadir_deg"]]
    noise_model: dict[str, float] = {k: float(v) for k, v in cfg["noise_model"].items()}

    cam = camera or _default_camera()
    rng = np.random.default_rng(used_seed)

    conditions: list[dict[str, Any]] = []
    for alt_m in altitudes:
        for off_deg in off_nadirs:
            cond = _simulate_condition(
                altitude_agl_m=alt_m,
                off_nadir_deg=off_deg,
                trials=used_trials,
                noise_model=noise_model,
                camera=cam,
                rng=rng,
                target_mean_error_m=target_m,
            )
            conditions.append(cond)

    passed = sum(1 for c in conditions if c["meets_target"])
    total = len(conditions)
    verdict = (
        f"Target <= {target_m:.1f} m mean error met in {passed} of {total} simulated conditions"
    )

    _ = (R_BC0, LocalTangentPlane)  # documented references

    return {
        "provenance": "simulated",
        "seed": used_seed,
        "trials_per_condition": used_trials,
        "total_trials": used_trials * total,
        "target_mean_error_m": target_m,
        "noise_model": noise_model,
        "conditions_passed": passed,
        "conditions_total": total,
        "verdict": verdict,
        "conditions": conditions,
    }
