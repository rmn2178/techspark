"""Unit tests for backend/app/spatial/ (RoadGraph, nearest facilities, isolation detection)."""

from __future__ import annotations

import json
import unittest

from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.hazard.damage import run_flood_analysis
from backend.app.spatial.access import run_spatial_analysis
from backend.app.spatial.network import RoadGraph


def _mini_roads() -> dict:
    # Diamond graph: N0 --(R1, 100m)-- N1 --(R2, 100m)-- N2
    #                 \--(R3, 300m)-- N3 --(R4, 300m)--/
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "id": "R1", "u": "N0", "v": "N1", "length_m": 100.0, "speed_kmh": 36.0
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[80.240, 13.005], [80.241, 13.005]],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "id": "R2", "u": "N1", "v": "N2", "length_m": 100.0, "speed_kmh": 36.0
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[80.241, 13.005], [80.242, 13.005]],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "id": "R3", "u": "N0", "v": "N3", "length_m": 300.0, "speed_kmh": 36.0
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[80.240, 13.005], [80.241, 13.004]],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "id": "R4", "u": "N3", "v": "N2", "length_m": 300.0, "speed_kmh": 36.0
                },
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[80.241, 13.004], [80.242, 13.005]],
                },
            },
        ],
    }


class TestSpatialAccess(unittest.TestCase):
    """Tests for road graph shortest path, detours on blocked roads, and isolation."""

    def test_shortest_path_and_detour_when_blocked(self) -> None:
        roads = _mini_roads()
        g_open = RoadGraph.from_geojson(roads)
        p_open = g_open.shortest_path("N0", "N2")
        self.assertIsNotNone(p_open)
        assert p_open is not None
        self.assertEqual(p_open["nodes"], ["N0", "N1", "N2"])
        self.assertAlmostEqual(p_open["length_m"], 200.0)
        self.assertAlmostEqual(p_open["travel_time_s"], 20.0)

        # Blocking R1 forces detour via N3 (600m, 60s)
        g_detour = RoadGraph.from_geojson(roads, blocked_road_ids={"R1"})
        p_detour = g_detour.shortest_path("N0", "N2")
        self.assertIsNotNone(p_detour)
        assert p_detour is not None
        self.assertEqual(p_detour["nodes"], ["N0", "N3", "N2"])
        self.assertAlmostEqual(p_detour["length_m"], 600.0)

        # Blocking both R1 and R3 isolates N2
        g_iso = RoadGraph.from_geojson(roads, blocked_road_ids={"R1", "R3"})
        self.assertIsNone(g_iso.shortest_path("N0", "N2"))

    def test_isolated_cluster_flagged_boat_or_air(self) -> None:
        roads = _mini_roads()
        facilities = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "id": "D1", "name": "Depot", "facility_type": "depot", "nearest_node": "N0"
                    },
                    "geometry": {"type": "Point", "coordinates": [80.240, 13.005]},
                }
            ],
        }
        road_statuses = [
            {"road_id": "R1", "blocked": True},
            {"road_id": "R2", "blocked": False},
            {"road_id": "R3", "blocked": True},
            {"road_id": "R4", "blocked": False},
        ]
        buildings = [
            {
                "building_id": "B_ISO",
                "inundation_exposure": "major",
                "centroid_lonlat": [80.242, 13.005],
            },
            {
                "building_id": "B_OK",
                "inundation_exposure": "none",
                "centroid_lonlat": [80.240, 13.005],
            },
        ]
        spatial = run_spatial_analysis(roads, facilities, road_statuses, buildings)
        self.assertIn("B_ISO", spatial["isolated_building_ids"])
        self.assertNotIn("B_OK", spatial["isolated_building_ids"])
        by_id = {b["building_id"]: b for b in spatial["building_access"]}
        self.assertEqual(by_id["B_ISO"]["required_mobility"], ["boat", "air"])
        self.assertEqual(by_id["B_OK"]["required_mobility"], ["road"])

    def test_demo_spatial_analysis(self) -> None:
        flood = run_flood_analysis(DEMO_DATA_DIR)
        roads = json.loads((DEMO_DATA_DIR / "roads.geojson").read_text(encoding="utf-8"))
        facilities = json.loads((DEMO_DATA_DIR / "facilities.geojson").read_text(encoding="utf-8"))
        spatial = run_spatial_analysis(
            roads, facilities, flood["road_statuses"], flood["building_exposures"]
        )
        self.assertEqual(spatial["graph_stats"]["node_count"], 16)
        self.assertGreater(len(spatial["blocked_road_ids"]), 0)
        self.assertIn("N0", spatial["nearest_facilities"])


if __name__ == "__main__":
    unittest.main()
