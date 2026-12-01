"""Unit tests for backend/app/hazard/ (SAR flood mask, building exposure, road blocking)."""

from __future__ import annotations

import unittest

import numpy as np
from shapely.geometry import Polygon, mapping

from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.hazard.damage import (
    assess_building_exposure,
    assess_road_blocking,
    run_flood_analysis,
)
from backend.app.hazard.flood import compute_flood_mask, mask_to_polygons
from backend.app.hazard.raster_io import make_synthetic_metadata


class TestFloodAndDamage(unittest.TestCase):
    """Tests for synthetic SAR flood masks, building severity cutoffs, and road blocking."""

    def test_synthetic_no_flood_full_flood_partial_flood(self) -> None:
        shape = (40, 40)
        bounds = [80.24, 13.00, 80.25, 13.01]
        meta = make_synthetic_metadata(shape, bounds)

        # 1. No flood
        before_dry = np.full(shape, -9.0, dtype=np.float32)
        after_dry = np.full(shape, -9.2, dtype=np.float32)
        mask_none = compute_flood_mask(before_dry, after_dry)
        self.assertEqual(int(mask_none.sum()), 0)
        self.assertEqual(mask_to_polygons(mask_none, meta), [])

        # 2. Full flood
        after_full = np.full(shape, -20.0, dtype=np.float32)
        mask_full = compute_flood_mask(before_dry, after_full)
        self.assertEqual(int(mask_full.sum()), shape[0] * shape[1])
        polys_full = mask_to_polygons(mask_full, meta)
        self.assertGreaterEqual(len(polys_full), 1)

        # 3. Partial flood (central 20x20 block)
        after_partial = before_dry.copy()
        after_partial[10:30, 10:30] = -21.0
        mask_partial = compute_flood_mask(before_dry, after_partial)
        self.assertGreater(int(mask_partial.sum()), 300)
        self.assertLess(int(mask_partial.sum()), 500)
        polys_partial = mask_to_polygons(mask_partial, meta)
        self.assertEqual(len(polys_partial), 1)
        self.assertGreater(polys_partial[0]["properties"]["area_m2"], 100.0)

    def test_building_inundation_exposure_cutoffs(self) -> None:
        # Flood covers x in [0.0, 1.0], y in [0.0, 1.0]
        flood_poly = {
            "type": "Feature",
            "properties": {"id": "F1"},
            "geometry": mapping(Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])),
        }
        # Four 1x1 buildings overlapping by 0.0, 0.15 (minor), 0.45 (major), 0.85 (inundated)
        buildings = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"id": "B_NONE", "building_type": "residential", "floors": 1},
                    "geometry": mapping(Polygon([(2.0, 0), (3.0, 0), (3.0, 1), (2.0, 1)])),
                },
                {
                    "type": "Feature",
                    "properties": {"id": "B_MINOR", "building_type": "residential", "floors": 1},
                    "geometry": mapping(Polygon([(0.85, 0), (1.85, 0), (1.85, 1), (0.85, 1)])),
                },
                {
                    "type": "Feature",
                    "properties": {"id": "B_MAJOR", "building_type": "residential", "floors": 2},
                    "geometry": mapping(Polygon([(0.55, 0), (1.55, 0), (1.55, 1), (0.55, 1)])),
                },
                {
                    "type": "Feature",
                    "properties": {"id": "B_INUND", "building_type": "clinic", "floors": 2},
                    "geometry": mapping(Polygon([(0.15, 0), (1.15, 0), (1.15, 1), (0.15, 1)])),
                },
            ],
        }
        res = {r["building_id"]: r for r in assess_building_exposure(buildings, [flood_poly])}
        self.assertEqual(res["B_NONE"]["inundation_exposure"], "none")
        self.assertEqual(res["B_MINOR"]["inundation_exposure"], "minor")
        self.assertEqual(res["B_MAJOR"]["inundation_exposure"], "major")
        self.assertEqual(res["B_INUND"]["inundation_exposure"], "inundated")

    def test_road_blocking_threshold(self) -> None:
        flood_poly = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
        roads = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {
                        "id": "R_PASS", "u": "N0", "v": "N1", "length_m": 100.0, "speed_kmh": 40.0
                    },
                    "geometry": {"type": "LineString", "coordinates": [[0.95, 0.5], [1.95, 0.5]]},
                },
                {
                    "type": "Feature",
                    "properties": {
                        "id": "R_BLOCK", "u": "N1", "v": "N2", "length_m": 100.0, "speed_kmh": 40.0
                    },
                    "geometry": {"type": "LineString", "coordinates": [[0.2, 0.5], [1.2, 0.5]]},
                },
            ],
        }
        res = {r["road_id"]: r for r in assess_road_blocking(roads, [flood_poly])}
        self.assertFalse(res["R_PASS"]["blocked"])
        self.assertTrue(res["R_BLOCK"]["blocked"])

    def test_demo_run_flood_analysis(self) -> None:
        out = run_flood_analysis(DEMO_DATA_DIR)
        summary = out["summary"]
        self.assertGreater(summary["flood_polygon_count"], 0)
        self.assertGreater(summary["exposed_buildings_total"], 0)
        self.assertGreater(summary["blocked_roads_count"], 0)
        self.assertEqual(summary["total_roads_count"], 24)


if __name__ == "__main__":
    unittest.main()
