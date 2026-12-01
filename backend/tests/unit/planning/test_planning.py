"""Unit tests for backend/app/planning/ (resources, priority scoring, routing, assignment)."""

from __future__ import annotations

import json
import unittest

from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.hazard.damage import run_flood_analysis
from backend.app.planning.assignment import assign_resources
from backend.app.planning.resources import load_assumptions, load_resources
from backend.app.planning.scoring import score_priority_zones
from backend.app.spatial.access import run_spatial_analysis


class TestPlanning(unittest.TestCase):
    """Tests for priority zone scoring, sensitivity note, and constrained assignment."""

    def test_zone_scoring_contributions_sum_to_total_and_sensitivity_note(self) -> None:
        flood = run_flood_analysis(DEMO_DATA_DIR)
        roads = json.loads((DEMO_DATA_DIR / "roads.geojson").read_text(encoding="utf-8"))
        facilities = json.loads((DEMO_DATA_DIR / "facilities.geojson").read_text(encoding="utf-8"))
        assumptions = load_assumptions()
        spatial = run_spatial_analysis(
            roads, facilities, flood["road_statuses"], flood["building_exposures"]
        )
        detections = [
            {"lon_deg": 80.2454, "lat_deg": 13.0049, "class": "person", "confidence": 0.91},
            {"lon_deg": 80.2465, "lat_deg": 13.0054, "class": "vehicle", "confidence": 0.84},
        ]
        zones = score_priority_zones(
            flood["building_exposures"], detections, facilities, spatial, assumptions
        )
        self.assertGreaterEqual(len(zones), 2)
        for idx, z in enumerate(zones, start=1):
            self.assertEqual(z["rank"], idx)
            contrib_sum = sum(z["factor_contributions"].values())
            self.assertAlmostEqual(contrib_sum, z["total_score"], places=5)
            self.assertIsInstance(z["sensitivity_note"], str)
            self.assertGreater(len(z["sensitivity_note"]), 10)

    def test_assignment_respects_mobility_capacity_and_no_double_assignment(self) -> None:
        flood = run_flood_analysis(DEMO_DATA_DIR)
        roads = json.loads((DEMO_DATA_DIR / "roads.geojson").read_text(encoding="utf-8"))
        facilities = json.loads((DEMO_DATA_DIR / "facilities.geojson").read_text(encoding="utf-8"))
        assumptions = load_assumptions()
        resources = load_resources()
        spatial = run_spatial_analysis(
            roads, facilities, flood["road_statuses"], flood["building_exposures"]
        )
        zones = score_priority_zones(
            flood["building_exposures"], [], facilities, spatial, assumptions
        )
        plan = assign_resources(
            zones, resources, spatial, roads, spatial["blocked_road_ids"]
        )

        assignments = plan["assignments"]
        self.assertGreater(len(assignments), 0)

        seen_units: set[str] = set()
        seen_zones: set[str] = set()
        blocked_set = set(spatial["blocked_road_ids"])
        zones_by_id = {z["zone_id"]: z for z in zones}

        for a in assignments:
            self.assertNotIn(a["unit_id"], seen_units)
            self.assertNotIn(a["zone_id"], seen_zones)
            seen_units.add(a["unit_id"])
            seen_zones.add(a["zone_id"])

            self.assertTrue(a["constraint_checks"]["no_double_assignment"])
            self.assertTrue(a["constraint_checks"]["mobility_compatible"])
            self.assertTrue(a["constraint_checks"]["no_blocked_edges_used"])
            self.assertGreater(a["capacity_people"], 0)
            self.assertEqual(a["route_geojson"]["type"], "LineString")
            self.assertGreaterEqual(len(a["route_geojson"]["coordinates"]), 2)
            self.assertIn("[template]", a["template_rationale"])

            # Verify no blocked edge used
            for eid in a["edge_ids"]:
                self.assertNotIn(eid, blocked_set)

            # Verify road unit is never sent to an isolated or boat/air-only zone
            z = zones_by_id[a["zone_id"]]
            if a["mobility"] == "road":
                self.assertFalse(z["isolated"])
                self.assertIn("road", z["required_mobility"])

    def test_road_unit_cannot_serve_isolated_zone(self) -> None:
        roads = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "id": "R1", "u": "N0", "v": "N1", "length_m": 200.0, "speed_kmh": 40.0
                    },
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [[80.240, 13.005], [80.242, 13.005]],
                    },
                }
            ],
        }
        zones = [
            {
                "zone_id": "Z-01",
                "rank": 1,
                "centroid_lonlat": [80.242, 13.005],
                "nearest_node": "N1",
                "exposed_people_estimate": 20,
                "isolated": True,
                "required_mobility": ["boat", "air"],
                "total_score": 0.9,
            }
        ]
        road_only_resources = {
            "units": [
                {
                    "id": "U-TRUCK",
                    "name": "Truck 1",
                    "unit_type": "rescue_truck",
                    "mobility": "road",
                    "capacity_people": 25,
                    "speed_kmh": 35.0,
                    "depot_id": "D1",
                    "depot_node": "N0",
                    "depot_lonlat": [80.240, 13.005],
                    "equipment": [],
                }
            ]
        }
        plan = assign_resources(zones, road_only_resources, {}, roads, ["R1"])
        self.assertEqual(len(plan["assignments"]), 0)
        self.assertEqual(len(plan["unassigned_units"]), 1)
        self.assertEqual(plan["unassigned_units"][0]["unit_id"], "U-TRUCK")


if __name__ == "__main__":
    unittest.main()
