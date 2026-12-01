"""Unit tests for backend/app/eval/ (Monte Carlo simulation, GCP evaluator, report writer)."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from backend.app.eval.georef_gcp import evaluate_gcp_csv
from backend.app.eval.georef_montecarlo import run_monte_carlo
from backend.app.eval.report import write_evaluation_report
from backend.app.geo.camera import CameraIntrinsics, UavPose
from backend.app.geo.georef import pixel_to_ground


class TestEvaluation(unittest.TestCase):
    """Tests for Monte Carlo georeferencing evaluation and GCP CSV evaluator."""

    def test_monte_carlo_deterministic_seed_and_nine_conditions(self) -> None:
        r1 = run_monte_carlo(seed=12345, trials_per_condition=200)
        r2 = run_monte_carlo(seed=12345, trials_per_condition=200)
        self.assertEqual(r1["provenance"], "simulated")
        self.assertEqual(len(r1["conditions"]), 9)
        self.assertEqual(r1["conditions_total"], 9)
        self.assertIn("Target <= 10.0 m mean error met in", r1["verdict"])
        self.assertEqual(r1["conditions"], r2["conditions"])
        for cond in r1["conditions"]:
            self.assertGreater(cond["mean_error_m"], 0.0)
            self.assertGreaterEqual(cond["p95_error_m"], cond["median_error_m"])
            self.assertGreater(len(cond["cdf_points"]), 10)

    def test_gcp_evaluator_exact_and_report_writer(self) -> None:
        cam = CameraIntrinsics(
            width_px=640,
            height_px=360,
            fx=560.0,
            fy=560.0,
            cx=320.0,
            cy=180.0,
            dist_coeffs=[0.0, 0.0, 0.0, 0.0, 0.0],
        )
        pose = UavPose(
            pose_id="p0",
            t_s=0.0,
            frame_index=0,
            lat_deg=13.005,
            lon_deg=80.245,
            alt_msl_m=102.0,
            rel_alt_m=90.0,
            yaw_deg=15.0,
            pitch_deg=0.0,
            roll_deg=0.0,
            gimbal_pitch_deg=-80.0,
            gimbal_yaw_deg=0.0,
            gimbal_roll_deg=0.0,
        )
        gt1 = pixel_to_ground(320.0, 180.0, pose, cam)
        gt2 = pixel_to_ground(420.0, 120.0, pose, cam)

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "gcps.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as fh:
                writer = csv.DictWriter(
                    fh,
                    fieldnames=[
                        "gcp_id",
                        "u_px",
                        "v_px",
                        "true_lat_deg",
                        "true_lon_deg",
                        "lat_deg",
                        "lon_deg",
                        "alt_msl_m",
                        "rel_alt_m",
                        "yaw_deg",
                        "pitch_deg",
                        "roll_deg",
                        "gimbal_pitch_deg",
                        "gimbal_yaw_deg",
                        "gimbal_roll_deg",
                        "provenance",
                    ],
                )
                writer.writeheader()
                for gcp_id, u, v, gt in [("G1", 320.0, 180.0, gt1), ("G2", 420.0, 120.0, gt2)]:
                    writer.writerow(
                        {
                            "gcp_id": gcp_id,
                            "u_px": u,
                            "v_px": v,
                            "true_lat_deg": gt.lat_deg,
                            "true_lon_deg": gt.lon_deg,
                            "lat_deg": pose.lat_deg,
                            "lon_deg": pose.lon_deg,
                            "alt_msl_m": pose.alt_msl_m,
                            "rel_alt_m": pose.rel_alt_m,
                            "yaw_deg": pose.yaw_deg,
                            "pitch_deg": pose.pitch_deg,
                            "roll_deg": pose.roll_deg,
                            "gimbal_pitch_deg": pose.gimbal_pitch_deg,
                            "gimbal_yaw_deg": pose.gimbal_yaw_deg,
                            "gimbal_roll_deg": pose.gimbal_roll_deg,
                            "provenance": "real",
                        }
                    )

            res = evaluate_gcp_csv(csv_path, cam)
            self.assertEqual(res["provenance"], "real")
            self.assertEqual(res["n_valid"], 2)
            self.assertTrue(res["meets_target"])
            self.assertLess(res["mean_error_m"], 1e-4)

            md_path = Path(tmpdir) / "EVALUATION_REPORT.md"
            mc = run_monte_carlo(seed=42, trials_per_condition=50)
            written = write_evaluation_report(mc, md_path)
            content = written.read_text(encoding="utf-8")
            self.assertIn("SIMULATED", content)
            self.assertIn(mc["verdict"], content)


if __name__ == "__main__":
    unittest.main()
