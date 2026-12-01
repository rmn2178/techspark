"""Unit tests for backend/app/geo/ (CRS, camera, DEM, and UAV georeferencing).

Covers:
    - Nadir centre pixel lands directly below the UAV.
    - 45-deg forward pitch at height h lands h metres ahead (North).
    - Yaw rotates forward offset clockwise from North (+90 deg -> East).
    - Project-then-unproject round trip < 1e-6 m across multiple poses and pixels.
    - Non-zero Brown-Conrady distortion round trip < 1e-6 m.
    - Horizon and sky rays rejected with valid=False.
    - Explicit lat/lon vs lon/lat ordering check.
    - Sign-convention canary test that fails if pitch/yaw/roll/camera sign flips.
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.geo.camera import CameraIntrinsics, UavPose, load_camera, load_telemetry
from backend.app.geo.crs import LocalTangentPlane, distance_m
from backend.app.geo.dem import FlatGroundElevation
from backend.app.geo.georef import (
    ground_to_pixel,
    pixel_to_ground,
    pixels_to_ground_batch,
)


def _make_camera(dist: list[float] | None = None) -> CameraIntrinsics:
    return CameraIntrinsics(
        width_px=640,
        height_px=360,
        fx=560.0,
        fy=560.0,
        cx=320.0,
        cy=180.0,
        dist_coeffs=dist if dist is not None else [0.0, 0.0, 0.0, 0.0, 0.0],
    )


def _make_pose(**overrides: float | int | str) -> UavPose:
    base: dict[str, float | int | str] = {
        "pose_id": "test-pose",
        "t_s": 0.0,
        "frame_index": 0,
        "lat_deg": 13.005,
        "lon_deg": 80.245,
        "alt_msl_m": 112.0,
        "rel_alt_m": 100.0,
        "yaw_deg": 0.0,
        "pitch_deg": 0.0,
        "roll_deg": 0.0,
        "gimbal_pitch_deg": -90.0,
        "gimbal_yaw_deg": 0.0,
        "gimbal_roll_deg": 0.0,
    }
    base.update(overrides)
    return UavPose(**base)  # type: ignore[arg-type]


class TestGeoref(unittest.TestCase):
    """Tests for georeferencing forward/inverse math and coordinate conventions."""

    def test_nadir_centre_pixel_directly_below_camera(self) -> None:
        cam = _make_camera()
        pose = _make_pose(rel_alt_m=100.0, gimbal_pitch_deg=-90.0)
        res = pixel_to_ground(cam.cx, cam.cy, pose, cam)
        self.assertTrue(res.valid)
        self.assertAlmostEqual(res.east_m, 0.0, places=9)
        self.assertAlmostEqual(res.north_m, 0.0, places=9)
        self.assertAlmostEqual(res.ground_range_m, 0.0, places=9)
        self.assertAlmostEqual(res.lat_deg, pose.lat_deg, places=9)
        self.assertAlmostEqual(res.lon_deg, pose.lon_deg, places=9)

    def test_45_deg_forward_pitch_lands_at_distance_h_north(self) -> None:
        cam = _make_camera()
        h_m = 80.0
        # Gimbal pitched -45 deg (45 deg below forward horizontal) at yaw=0 -> +h_m North
        pose = _make_pose(rel_alt_m=h_m, gimbal_pitch_deg=-45.0, yaw_deg=0.0)
        res = pixel_to_ground(cam.cx, cam.cy, pose, cam)
        self.assertTrue(res.valid)
        self.assertAlmostEqual(res.north_m, h_m, places=6)
        self.assertAlmostEqual(res.east_m, 0.0, places=6)
        self.assertAlmostEqual(res.ground_range_m, h_m, places=6)
        self.assertGreater(res.lat_deg, pose.lat_deg)

    def test_yaw_rotates_offset_clockwise_from_north(self) -> None:
        cam = _make_camera()
        h_m = 100.0
        # Yaw = +90 deg (facing East) with gimbal_pitch = -45 deg -> lands h_m East
        pose = _make_pose(rel_alt_m=h_m, gimbal_pitch_deg=-45.0, yaw_deg=90.0)
        res = pixel_to_ground(cam.cx, cam.cy, pose, cam)
        self.assertTrue(res.valid)
        self.assertAlmostEqual(res.east_m, h_m, places=6)
        self.assertAlmostEqual(res.north_m, 0.0, places=6)
        self.assertGreater(res.lon_deg, pose.lon_deg)

    def test_project_unproject_round_trip_under_1e_6_m(self) -> None:
        cam = _make_camera()
        poses = [
            _make_pose(
                rel_alt_m=60.0, yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0, gimbal_pitch_deg=-90.0
            ),
            _make_pose(
                rel_alt_m=100.0, yaw_deg=37.5, pitch_deg=5.0, roll_deg=-4.0, gimbal_pitch_deg=-70.0
            ),
            _make_pose(
                rel_alt_m=120.0, yaw_deg=215.0, pitch_deg=-3.0, roll_deg=6.0, gimbal_pitch_deg=-55.0
            ),
        ]
        pixels = [(320.0, 180.0), (120.0, 90.0), (540.0, 290.0), (60.0, 300.0)]
        for pose in poses:
            ltp = LocalTangentPlane(pose.lat_deg, pose.lon_deg)
            for u, v in pixels:
                g1 = pixel_to_ground(u, v, pose, cam)
                self.assertTrue(g1.valid)
                u2, v2 = ground_to_pixel(g1.lat_deg, g1.lon_deg, pose, cam)
                self.assertAlmostEqual(u, u2, places=6)
                self.assertAlmostEqual(v, v2, places=6)
                g2 = pixel_to_ground(u2, v2, pose, cam)
                err_m = ltp.distance_m(g1.lat_deg, g1.lon_deg, g2.lat_deg, g2.lon_deg)
                self.assertLess(err_m, 1e-6)

    def test_distortion_round_trip(self) -> None:
        cam = _make_camera(dist=[-0.18, 0.06, 0.0015, -0.001, -0.01])
        pose = _make_pose(
            rel_alt_m=95.0, yaw_deg=45.0, pitch_deg=2.0, roll_deg=-2.0, gimbal_pitch_deg=-75.0
        )
        ltp = LocalTangentPlane(pose.lat_deg, pose.lon_deg)
        for u, v in [(320.0, 180.0), (100.0, 80.0), (560.0, 310.0)]:
            g1 = pixel_to_ground(u, v, pose, cam)
            self.assertTrue(g1.valid)
            u2, v2 = ground_to_pixel(g1.lat_deg, g1.lon_deg, pose, cam)
            self.assertAlmostEqual(u, u2, places=5)
            self.assertAlmostEqual(v, v2, places=5)
            g2 = pixel_to_ground(u2, v2, pose, cam)
            err_m = ltp.distance_m(g1.lat_deg, g1.lon_deg, g2.lat_deg, g2.lon_deg)
            self.assertLess(err_m, 1e-6)

    def test_horizon_and_sky_rays_rejected(self) -> None:
        cam = _make_camera()
        # Level forward camera: centre pixel is on the horizon (d_down == 0)
        pose_horizon = _make_pose(gimbal_pitch_deg=0.0)
        res_h = pixel_to_ground(cam.cx, cam.cy, pose_horizon, cam)
        self.assertFalse(res_h.valid)
        self.assertEqual(res_h.reason, "ray_above_horizon")

        # Sky pixel (v < cy) points upward (d_down < 0)
        res_sky = pixel_to_ground(cam.cx, 10.0, pose_horizon, cam)
        self.assertFalse(res_sky.valid)
        self.assertEqual(res_sky.reason, "ray_above_horizon")

        # Max range exceeded check
        pose_shallow = _make_pose(rel_alt_m=100.0, gimbal_pitch_deg=-1.0)
        res_far = pixel_to_ground(cam.cx, cam.cy, pose_shallow, cam, max_range_m=500.0)
        self.assertFalse(res_far.valid)
        self.assertEqual(res_far.reason, "exceeds_max_range_m")

    def test_latlon_vs_lonlat_order_and_metric_distance(self) -> None:
        ltp = LocalTangentPlane(13.005, 80.245)
        lat_n, lon_n = ltp.en_to_latlon(0.0, 100.0)
        # Moving +100 m North increases latitude, keeps longitude nearly unchanged
        self.assertGreater(lat_n, 13.005)
        self.assertAlmostEqual(lon_n, 80.245, places=6)
        self.assertAlmostEqual(distance_m(13.005, 80.245, lat_n, lon_n), 100.0, places=3)

        lat_e, lon_e = ltp.en_to_latlon(100.0, 0.0)
        # Moving +100 m East increases longitude, keeps latitude nearly unchanged
        self.assertGreater(lon_e, 80.245)
        self.assertAlmostEqual(lat_e, 13.005, places=6)
        self.assertAlmostEqual(ltp.distance_m(13.005, 80.245, lat_e, lon_e), 100.0, places=3)

    def test_sign_convention_canary(self) -> None:
        """Canary test: fails immediately if any camera/body/NED sign convention is flipped."""
        cam = _make_camera()
        pose = _make_pose(
            rel_alt_m=100.0, yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0, gimbal_pitch_deg=-90.0
        )
        # At nadir, yaw=0:
        #   increasing u_px (+x_c) -> body +Y (right) -> East (+east_m)
        #   decreasing v_px (-y_c) -> body +X (forward) -> North (+north_m)
        res_right = pixel_to_ground(cam.cx + 100.0, cam.cy, pose, cam)
        res_top = pixel_to_ground(cam.cx, cam.cy - 100.0, pose, cam)
        expected_offset = 100.0 * (100.0 / cam.fx)
        self.assertAlmostEqual(res_right.east_m, expected_offset, places=6)
        self.assertAlmostEqual(res_right.north_m, 0.0, places=6)
        self.assertAlmostEqual(res_top.north_m, expected_offset, places=6)
        self.assertAlmostEqual(res_top.east_m, 0.0, places=6)

        # Positive roll (+10 deg, right wing down) on nadir camera tilts +Z_b toward -Y_b (West)
        pose_roll = _make_pose(rel_alt_m=100.0, roll_deg=10.0, gimbal_pitch_deg=-90.0)
        res_roll = pixel_to_ground(cam.cx, cam.cy, pose_roll, cam)
        self.assertLess(res_roll.east_m, 0.0)
        self.assertAlmostEqual(res_roll.east_m, -100.0 * math.tan(math.radians(10.0)), places=5)

    def test_batch_matches_single_and_demo_loaders(self) -> None:
        cam = load_camera(DEMO_DATA_DIR / "uav" / "camera.json")
        poses = load_telemetry(DEMO_DATA_DIR / "uav" / "telemetry.csv")
        self.assertEqual(len(poses), 30)
        uv = np.array([[320.0, 180.0], [200.0, 100.0], [500.0, 260.0]])
        batch = pixels_to_ground_batch(uv, poses[0], cam, elevation_model=FlatGroundElevation(12.0))
        self.assertEqual(len(batch), 3)
        for i, (u, v) in enumerate(uv):
            single = pixel_to_ground(
                float(u), float(v), poses[0], cam, elevation_model=FlatGroundElevation(12.0)
            )
            self.assertAlmostEqual(batch[i].lat_deg, single.lat_deg, places=9)
            self.assertAlmostEqual(batch[i].lon_deg, single.lon_deg, places=9)


if __name__ == "__main__":
    unittest.main()
