"""Damage Analyst agent: SAR flood delineation, building inundation exposure, road blocking.

Inputs/Outputs: Delegates to backend.app.hazard.damage.run_flood_analysis and populates
MissionState flood polygons, building exposures, and blocked road IDs.
Conventions: Flood-overlap severity is explicitly named 'inundation_exposure'.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.agents.base import BaseAgent
from backend.app.agents.state import MissionState
from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.hazard.damage import run_flood_analysis


class DamageAnalystAgent(BaseAgent):
    """Deterministic SAR flood mask and inundation-exposure assessment agent."""

    agent_name = "damage_analyst"
    role = "SAR flood delineation, building inundation exposure, and road blocking"

    def __init__(self, *, demo_dir: Path = DEMO_DATA_DIR) -> None:
        self._demo_dir = demo_dir

    def _execute(self, state: MissionState) -> dict[str, Any]:
        result = run_flood_analysis(self._demo_dir)
        summary = result["summary"]

        state.flood_polygons_geojson = {
            "type": "FeatureCollection",
            "properties": {
                "provenance": result["provenance"],
                "basis": "sar_inundation_exposure",
            },
            "features": result["flood_polygons"],
        }
        state.flood_area_m2 = float(summary["total_flood_area_m2"])
        state.building_exposures = list(result["building_exposures"])
        state.road_statuses = list(result["road_statuses"])
        state.blocked_road_ids = list(summary["blocked_road_ids"])

        return {
            "mode": "deterministic",
            "tools_used": [
                "compute_flood_mask",
                "assess_building_exposure",
                "assess_road_blocking",
            ],
            "status": "completed",
            "input_summary": {
                "satellite_dir": str(self._demo_dir.name),
            },
            "output_summary": {
                "flood_area_m2": state.flood_area_m2,
                "exposed_buildings_total": summary["exposed_buildings_total"],
                "building_counts_by_inundation_exposure": summary[
                    "building_counts_by_inundation_exposure"
                ],
                "blocked_roads_count": summary["blocked_roads_count"],
            },
            "notes": "Flood overlap reported as inundation_exposure proxy from before/after SAR.",
        }
