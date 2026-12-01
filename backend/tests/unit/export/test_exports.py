"""Unit tests for GeoJSON/CSV/SITREP exports, JSON Schema validation, and formula neutralization."""

from __future__ import annotations

import csv
import io
import unittest

import jsonschema

from backend.app.agents.state import MissionState, VerifierCheck, VerifierReport
from backend.app.export.csv_export import detections_to_csv, neutralize_csv_cell
from backend.app.export.geojson import detections_to_geojson, load_schema
from backend.app.export.sitrep import build_sitrep_data, render_sitrep_html
from backend.app.perception.types import GeorefDetection, GeorefMetadata


class TestExports(unittest.TestCase):
    def _sample_detection(self, *, det_id: str = "DET-001") -> GeorefDetection:
        return GeorefDetection(
            id=det_id,
            class_name="person",
            confidence=0.91,
            bbox_px=(120.0, 80.0, 136.0, 96.0),
            frame_index=4,
            video_time_s=0.8,
            timestamp_utc="2025-12-01T06:00:00.800000Z",
            source="uav_video",
            track_id=1,
            lat_deg=13.00512,
            lon_deg=80.24588,
            georef=GeorefMetadata(
                method="pinhole_flat_ground", altitude_agl_m=90.0, pose_id="pose-0004"
            ),
            severity="major",
            basis="uav_detection",
            zone_id="Z-01",
            provenance="simulated",
            backend="reference",
            observation_count=5,
        )

    def test_geojson_lon_lat_order_and_schema_validation(self) -> None:
        det = self._sample_detection()
        fc = detections_to_geojson(
            [det], run_id="abcdef123456", provenance="simulated", backend="reference"
        )
        schema = load_schema("detections.schema.json")
        jsonschema.validate(instance=fc, schema=schema)

        coords = fc["features"][0]["geometry"]["coordinates"]
        # RFC 7946 strictly [lon, lat]: Chennai lon ~80.24, lat ~13.00
        self.assertGreater(coords[0], 70.0)
        self.assertLess(coords[1], 20.0)

    def test_plan_schema_validation(self) -> None:
        schema = load_schema("plan.schema.json")
        plan_payload = {
            "run_id": "abcdef123456",
            "provenance": "simulated",
            "rationale_source": "template",
            "verifier_passed": True,
            "checks": [{"name": "no_unit_double_assigned", "passed": True, "detail": "OK"}],
            "assignments": [
                {
                    "unit_id": "UNIT-BOAT-01",
                    "unit_name": "Swiftwater Boat Team Alpha",
                    "mobility": "boat",
                    "capacity_people": 18,
                    "assigned_people": 12,
                    "zone_id": "Z-01",
                    "route_distance_m": 450.0,
                    "eta_min": 1.5,
                    "rationale": "Assigned UNIT-BOAT-01 to Z-01.",
                    "rationale_source": "template",
                    "constraint_checks": {"no_unit_double_assigned": True},
                }
            ],
        }
        jsonschema.validate(instance=plan_payload, schema=schema)

    def test_csv_export_and_formula_injection_neutralization(self) -> None:
        self.assertEqual(neutralize_csv_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(neutralize_csv_cell("+SUM(A1:A2)"), "'+SUM(A1:A2)")
        self.assertEqual(neutralize_csv_cell("-2+3"), "'-2+3")
        self.assertEqual(neutralize_csv_cell("@HYPERLINK"), "'@HYPERLINK")
        self.assertEqual(neutralize_csv_cell(80.245), "80.245")

        det = self._sample_detection(det_id="=1+1")
        csv_text = detections_to_csv([det])
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "'=1+1")
        self.assertEqual(rows[0]["class"], "person")

    def test_schema_loader_rejects_traversal(self) -> None:
        with self.assertRaises(ValueError):
            load_schema("../geojson.py")
        with self.assertRaises(ValueError):
            load_schema("../../etc/passwd")

    def test_sitrep_html_escapes_untrusted_text_and_has_no_inline_styles(self) -> None:
        state = MissionState(
            run_id="abcdef123456",
            mission_name='<script>alert("xss")</script>',
            visual_summary="Summary text",
            verifier_report=VerifierReport(
                passed=True,
                checks=[VerifierCheck(name="no_unit_double_assigned", passed=True, detail="OK")],
            ),
        )
        data = build_sitrep_data(state)
        self.assertEqual(data["run_id"], "abcdef123456")

        html_doc = render_sitrep_html(state)
        self.assertNotIn("<script>", html_doc)
        self.assertIn("&lt;script&gt;", html_doc)
        self.assertNotIn("style=", html_doc)


if __name__ == "__main__":
    unittest.main()
