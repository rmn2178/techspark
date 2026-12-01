"""UAV pixel-to-ground and ground-to-pixel georeferencing engine.

Purpose:
    Project image pixel coordinates (u_px, v_px) from a calibrated UAV camera
    with known GNSS position, airframe attitude, and gimbal orientation onto
    the ground plane in WGS84 (lat_deg, lon_deg) and local metric ENU offsets.
    Also provides the exact inverse ground_to_pixel() for round-trip verification.

Coordinate Frame & Sign Conventions:
    - Datum: WGS84 (EPSG:4326). Metric projections use a centred Azimuthal
      Equidistant LocalTangentPlane (metres).
    - Camera frame (c): +x right (increasing u_px), +y down (increasing v_px),
      +z forward along the optical axis.
    - Body frame (b): +x forward (nose), +y right (starboard), +z down.
    - NED frame (n): +x North, +y East, +z Down.
    - Intrinsic Z-Y-X Euler angles (yaw -> pitch -> roll) in degrees:
        * yaw_deg (+psi about +Z down): clockwise from North (+90 deg = East).
        * pitch_deg (+theta about +Y right): nose UP (+45 deg pitches +X toward -Z).
        * roll_deg (+phi about +X forward): right wing DOWN (+90 deg rolls +Y to +Z).
    - Base camera-to-body mounting matrix R_bc0 (at gimbal angles = 0 deg, level forward):
        x_c -> +y_b, y_c -> +z_b, z_c -> +x_b.
    - Gimbal rotation R_bc = R_z(gimbal_yaw) @ R_y(gimbal_pitch) @ R_x(gimbal_roll) @ R_bc0.
      At gimbal_pitch_deg = -90 deg (nadir) with zero gimbal yaw/roll:
        * camera +z aligns with body +Z (down),
        * camera +y aligns with body -X (aft),
        * camera +x aligns with body +Y (right).
    - Body-to-NED rotation R_nb = R_z(yaw) @ R_y(pitch) @ R_x(roll).
    - Ray in NED: d_ned = R_nb @ R_bc @ r_c, where r_c = [x_norm, y_norm, 1]^T.
    - Ground intersection (flat ground at h_agl = pose.rel_alt_m):
        Requires d_down > MIN_DOWN_RAY_COMPONENT and slant/ground range <= max_range_m.
        t = h_agl / d_down, north_m = t * d_north, east_m = t * d_east.

Inputs/Outputs:
    - pixel_to_ground(u_px, v_px, pose, camera, max_range_m=2000.0) -> GeorefResult
    - pixels_to_ground_batch(uv_px, pose, camera, max_range_m=2000.0) -> list[GeorefResult]
    - ground_to_pixel(lat_deg, lon_deg, pose, camera) -> tuple[float, float]
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from backend.app.core.compat import StrictModel
from backend.app.core.constants import DEFAULT_GEOREF_MAX_RANGE_M, MIN_DOWN_RAY_COMPONENT
from backend.app.geo.camera import CameraIntrinsics, UavPose
from backend.app.geo.crs import LocalTangentPlane
from backend.app.geo.dem import ElevationModel

# Base camera-to-body rotation when gimbal_pitch = gimbal_yaw = gimbal_roll = 0 deg:
# camera x (right) -> body +y (right)
# camera y (down)  -> body +z (down)
# camera z (fwd)   -> body +x (forward)
R_BC0 = np.array(
    [
        [0.0, 0.0, 1.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
    ],
    dtype=np.float64,
)

_UNDISTORT_CRITERIA = (
    cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER,
    50,
    1e-12,
)


class GeorefResult(StrictModel):
    """Result of projecting a single image pixel onto the ground."""

    lat_deg: float
    lon_deg: float
    east_m: float
    north_m: float
    ground_range_m: float
    valid: bool
    reason: str = ""


def _rot_x(angle_deg: float) -> np.ndarray:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def _rot_y(angle_deg: float) -> np.ndarray:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def _rot_z(angle_deg: float) -> np.ndarray:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def rotation_camera_to_body(pose: UavPose) -> np.ndarray:
    """Compute 3x3 rotation matrix R_bc from camera frame to UAV body frame."""
    r_gimbal = (
        _rot_z(pose.gimbal_yaw_deg)
        @ _rot_y(pose.gimbal_pitch_deg)
        @ _rot_x(pose.gimbal_roll_deg)
    )
    return r_gimbal @ R_BC0


def rotation_body_to_ned(pose: UavPose) -> np.ndarray:
    """Compute 3x3 rotation matrix R_nb from UAV body frame to local NED frame."""
    return _rot_z(pose.yaw_deg) @ _rot_y(pose.pitch_deg) @ _rot_x(pose.roll_deg)


def rotation_camera_to_ned(pose: UavPose) -> np.ndarray:
    """Compute combined 3x3 rotation matrix R_nc = R_nb @ R_bc."""
    return rotation_body_to_ned(pose) @ rotation_camera_to_body(pose)


def _undistort_pixels(uv_px: np.ndarray, camera: CameraIntrinsics) -> np.ndarray:
    """Undistort Nx2 pixel array to Nx2 normalised camera coordinates (x_c/z_c, y_c/z_c)."""
    pts = np.asarray(uv_px, dtype=np.float64).reshape(-1, 1, 2)
    if np.all(camera.dist_array == 0.0):
        # Exact algebraic path when distortion is zero
        u = pts[:, 0, 0]
        v = pts[:, 0, 1]
        x = (u - camera.cx) / camera.fx
        y = (v - camera.cy) / camera.fy
        return np.column_stack((x, y))

    if hasattr(cv2, "undistortPointsIter"):
        undist = cv2.undistortPointsIter(
            pts, camera.camera_matrix, camera.dist_array, None, None, _UNDISTORT_CRITERIA
        )
    else:
        undist = cv2.undistortPoints(pts, camera.camera_matrix, camera.dist_array)
    return np.asarray(undist, dtype=np.float64).reshape(-1, 2)


def pixels_to_ground_batch(
    uv_px: np.ndarray,
    pose: UavPose,
    camera: CameraIntrinsics,
    max_range_m: float = DEFAULT_GEOREF_MAX_RANGE_M,
    elevation_model: ElevationModel | None = None,
) -> list[GeorefResult]:
    """Vectorised projection of Nx2 pixel coordinates onto the ground plane."""
    uv_arr = np.asarray(uv_px, dtype=np.float64)
    if uv_arr.size == 0:
        return []
    if uv_arr.ndim == 1:
        uv_arr = uv_arr.reshape(1, 2)
    if uv_arr.shape[1] != 2:
        raise ValueError(f"uv_px must have shape (N, 2); got {uv_arr.shape}")

    norm_xy = _undistort_pixels(uv_arr, camera)
    n_pts = norm_xy.shape[0]
    rays_c = np.column_stack((norm_xy, np.ones(n_pts, dtype=np.float64)))  # (N, 3)

    r_nc = rotation_camera_to_ned(pose)
    rays_ned = rays_c @ r_nc.T  # (N, 3): [d_north, d_east, d_down]

    d_north = rays_ned[:, 0]
    d_east = rays_ned[:, 1]
    d_down = rays_ned[:, 2]

    h_agl_m = float(pose.rel_alt_m)
    if elevation_model is not None:
        ground_elev_m = elevation_model.get_elevation_m(pose.lat_deg, pose.lon_deg)
        candidate_h = float(pose.alt_msl_m) - ground_elev_m
        if candidate_h > 0.0:
            h_agl_m = candidate_h

    down_ok = d_down > MIN_DOWN_RAY_COMPONENT
    safe_down = np.where(down_ok, d_down, 1.0)
    t = h_agl_m / safe_down

    north_m = np.where(down_ok, t * d_north, 0.0)
    east_m = np.where(down_ok, t * d_east, 0.0)
    ground_range_m = np.hypot(east_m, north_m)
    range_ok = ground_range_m <= float(max_range_m)

    ltp = LocalTangentPlane(pose.lat_deg, pose.lon_deg)
    valid_mask = down_ok & range_ok

    lat_arr = np.full(n_pts, pose.lat_deg, dtype=np.float64)
    lon_arr = np.full(n_pts, pose.lon_deg, dtype=np.float64)
    if np.any(valid_mask):
        v_lat, v_lon = ltp.en_to_latlon_batch(east_m[valid_mask], north_m[valid_mask])
        lat_arr[valid_mask] = v_lat
        lon_arr[valid_mask] = v_lon

    results: list[GeorefResult] = []
    for i in range(n_pts):
        if not down_ok[i]:
            results.append(
                GeorefResult(
                    lat_deg=pose.lat_deg,
                    lon_deg=pose.lon_deg,
                    east_m=0.0,
                    north_m=0.0,
                    ground_range_m=float("inf"),
                    valid=False,
                    reason="ray_above_horizon",
                )
            )
        elif not range_ok[i]:
            results.append(
                GeorefResult(
                    lat_deg=pose.lat_deg,
                    lon_deg=pose.lon_deg,
                    east_m=float(east_m[i]),
                    north_m=float(north_m[i]),
                    ground_range_m=float(ground_range_m[i]),
                    valid=False,
                    reason="exceeds_max_range_m",
                )
            )
        else:
            results.append(
                GeorefResult(
                    lat_deg=float(lat_arr[i]),
                    lon_deg=float(lon_arr[i]),
                    east_m=float(east_m[i]),
                    north_m=float(north_m[i]),
                    ground_range_m=float(ground_range_m[i]),
                    valid=True,
                    reason="",
                )
            )
    return results


def pixel_to_ground(
    u_px: float,
    v_px: float,
    pose: UavPose,
    camera: CameraIntrinsics,
    max_range_m: float = DEFAULT_GEOREF_MAX_RANGE_M,
    elevation_model: ElevationModel | None = None,
) -> GeorefResult:
    """Project a single image pixel (u_px, v_px) onto the ground plane."""
    return pixels_to_ground_batch(
        np.array([[float(u_px), float(v_px)]], dtype=np.float64),
        pose=pose,
        camera=camera,
        max_range_m=max_range_m,
        elevation_model=elevation_model,
    )[0]


def ground_to_pixel(
    lat_deg: float,
    lon_deg: float,
    pose: UavPose,
    camera: CameraIntrinsics,
    elevation_model: ElevationModel | None = None,
) -> tuple[float, float]:
    """Exact inverse projection from WGS84 ground point (lat_deg, lon_deg) to pixel (u_px, v_px)."""
    ltp = LocalTangentPlane(pose.lat_deg, pose.lon_deg)
    east_m, north_m = ltp.latlon_to_en(lat_deg, lon_deg)

    h_agl_m = float(pose.rel_alt_m)
    if elevation_model is not None:
        ground_elev_m = elevation_model.get_elevation_m(pose.lat_deg, pose.lon_deg)
        candidate_h = float(pose.alt_msl_m) - ground_elev_m
        if candidate_h > 0.0:
            h_agl_m = candidate_h

    vec_ned = np.array([north_m, east_m, h_agl_m], dtype=np.float64)
    r_nc = rotation_camera_to_ned(pose)
    vec_c = r_nc.T @ vec_ned

    if vec_c[2] <= MIN_DOWN_RAY_COMPONENT:
        raise ValueError("Ground point lies behind or on the camera focal plane")

    if np.all(camera.dist_array == 0.0):
        u_px = camera.cx + camera.fx * (vec_c[0] / vec_c[2])
        v_px = camera.cy + camera.fy * (vec_c[1] / vec_c[2])
        return float(u_px), float(v_px)

    obj_pts = vec_c.reshape(1, 1, 3)
    zeros = np.zeros((3, 1), dtype=np.float64)
    img_pts, _ = cv2.projectPoints(
        obj_pts, zeros, zeros, camera.camera_matrix, camera.dist_array
    )
    u_px = float(img_pts[0, 0, 0])
    v_px = float(img_pts[0, 0, 1])
    return u_px, v_px
