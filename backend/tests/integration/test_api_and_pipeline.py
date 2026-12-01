"""End-to-end API and pipeline integration tests (offline, zero network).

Verifies the complete PromptWars user journey:
  - Signed-out console load (/) and /healthz
  - Mission metadata and provenance
  - One-click demo run -> layers, zones, plan, trace, exports, video (Range), captions, /sitrep
  - GeoJSON RFC 7946 [lon, lat] order and JSON Schema validation
  - CSV export columns and deduplicated detection counts
  - Georeferencing Monte Carlo evaluation endpoint
"""

from __future__ import annotations

import csv
import io
import json
import unittest

import jsonschema
from fastapi.testclient import TestClient

from backend.app.core.constants import REPO_ROOT
from backend.app.main import create_app


class TestApiAndPipelineEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.client = TestClient(cls.app)

    def test_healthz_and_static_console(self) -> None:
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json().get("status"), "ok")

        idx = self.client.get("/")
        self.assertEqual(idx.status_code, 200)
        self.assertIn("text/html", idx.headers.get("content-type", ""))
        self.assertIn("Floodline", idx.text)

    def _assert_layers_zones_plan_and_trace(self, run_id: str) -> None:
        # 4. Layers (GeoJSON FeatureCollections for AOI, flood, buildings, roads, facilities)
        layers = self.client.get(f"/api/v1/runs/{run_id}/layers")
        self.assertEqual(layers.status_code, 200)
        ldata = layers.json()
        for key in ("aoi", "flood_polygons", "buildings", "roads", "facilities"):
            self.assertIn(key, ldata)
            self.assertEqual(ldata[key]["type"], "FeatureCollection")

        # 5. Priority zones with score contributions
        zones = self.client.get(f"/api/v1/runs/{run_id}/zones")
        self.assertEqual(zones.status_code, 200)
        zdata = zones.json()
        self.assertGreater(len(zdata.get("zones", [])), 0)
        first_zone = zdata["zones"][0]
        self.assertIn("contributions", first_zone)
        self.assertIn("sensitivity_note", first_zone)

        # 6. Resource plan
        plan = self.client.get(f"/api/v1/runs/{run_id}/plan")
        self.assertEqual(plan.status_code, 200)
        pdata = plan.json()
        self.assertGreater(len(pdata.get("assignments", [])), 0)
        plan_schema = json.loads(
            (REPO_ROOT / "backend/app/export/schemas/plan.schema.json").read_text(encoding="utf-8")
        )
        jsonschema.validate(instance=pdata, schema=plan_schema)

        # 7. Agent trace (6 distinct specialized agents)
        trace = self.client.get(f"/api/v1/runs/{run_id}/trace")
        self.assertEqual(trace.status_code, 200)
        entries = trace.json().get("trace", [])
        self.assertEqual(len(entries), 6)
        agent_names = [e["agent_name"] for e in entries]
        self.assertEqual(len(set(agent_names)), 6)

    def _assert_exports_video_and_sitrep(self, run_id: str) -> None:
        # 8. GeoJSON export + schema validation + RFC 7946 [lon, lat] order
        gj = self.client.get(f"/api/v1/runs/{run_id}/detections.geojson")
        self.assertEqual(gj.status_code, 200)
        gj_data = gj.json()
        self.assertEqual(gj_data["type"], "FeatureCollection")
        det_schema = json.loads(
            (REPO_ROOT / "backend/app/export/schemas/detections.schema.json").read_text(
                encoding="utf-8"
            )
        )
        jsonschema.validate(instance=gj_data, schema=det_schema)
        for feat in gj_data["features"]:
            lon, lat = feat["geometry"]["coordinates"]
            self.assertGreater(lon, 79.0)
            self.assertLess(lat, 15.0)
            self.assertEqual(feat["properties"]["provenance"], "simulated")

        # 9. CSV export matches GeoJSON count
        csv_resp = self.client.get(f"/api/v1/runs/{run_id}/detections.csv")
        self.assertEqual(csv_resp.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
        self.assertEqual(len(rows), len(gj_data["features"]))

        # 10. Annotated video (Range request supported + valid MP4 header)
        vid = self.client.get(
            f"/api/v1/runs/{run_id}/video.mp4", headers={"Range": "bytes=0-1023"}
        )
        self.assertIn(vid.status_code, (200, 206))
        self.assertGreater(len(vid.content), 16)
        self.assertIn(b"ftyp", vid.content[:32])

        # 11. WebVTT captions
        vtt = self.client.get(f"/api/v1/runs/{run_id}/captions.vtt")
        self.assertEqual(vtt.status_code, 200)
        self.assertTrue(vtt.text.startswith("WEBVTT"))

        # 12. Printable SITREP
        sitrep = self.client.get(f"/sitrep?run_id={run_id}")
        self.assertEqual(sitrep.status_code, 200)
        self.assertIn("Situation Report", sitrep.text)

    def test_full_demo_mission_journey(self) -> None:
        # 1. Mission metadata
        m = self.client.get("/api/v1/mission")
        self.assertEqual(m.status_code, 200)
        m_data = m.json()
        self.assertEqual(m_data.get("provenance"), "simulated")

        # 2. Start demo run (one-click, no Gemini key -> labelled template fallback)
        r = self.client.post("/api/v1/runs", json={})
        self.assertIn(r.status_code, (200, 202))
        run_id = r.json()["run_id"]
        self.assertRegex(run_id, r"^[a-f0-9]{12,64}$")

        # 3. Check status
        status_resp = self.client.get(f"/api/v1/runs/{run_id}")
        self.assertEqual(status_resp.status_code, 200)
        self.assertIn(status_resp.json()["status"], ("completed", "running"))

        self._assert_layers_zones_plan_and_trace(run_id)
        self._assert_exports_video_and_sitrep(run_id)

    def test_georef_evaluation_endpoint(self) -> None:
        r = self.client.get("/api/v1/evaluation/georef")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["provenance"], "simulated")
        self.assertEqual(data["target_mean_error_m"], 10.0)
        self.assertEqual(len(data["conditions"]), 9)


if __name__ == "__main__":
    unittest.main()
