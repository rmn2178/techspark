"""Spatial Reasoner agent: road-graph accessibility, depot reach, and cut-off clusters.

Inputs/Outputs: Delegates to backend.app.spatial.access.run_spatial_analysis and updates
MissionState.access_summary, facilities, and cutoff_building_ids.
Conventions: Blocked edges are removed before running multi-source Dijkstra from staging depots.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.app.agents.base import BaseAgent
from backend.app.agents.state import MissionState
from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.spatial.access import run_spatial_analysis


class SpatialReasonerAgent(BaseAgent):
    """Deterministic road-network accessibility and facility proximity agent."""

    agent_name = "spatial_reasoner"
    role = "Road-network accessibility, facility proximity, and cut-off cluster detection"

    def __init__(self, *, demo_dir: Path = DEMO_DATA_DIR) -> None:
        self._demo_dir = demo_dir

    def _execute(self, state: MissionState) -> dict[str, Any]:
        roads_geojson = json.loads((self._demo_dir / "roads.geojson").read_text(encoding="utf-8"))
        facilities_geojson = json.loads(
            (self._demo_dir / "facilities.geojson").read_text(encoding="utf-8")
        )

        spatial_res = run_spatial_analysis(
            roads_geojson=roads_geojson,
            facilities_geojson=facilities_geojson,
            road_statuses=state.road_statuses,
            building_exposures=state.building_exposures,
        )

        state.access_summary = spatial_res
        state.cutoff_building_ids = list(spatial_res["isolated_building_ids"])
        state.facilities = [
            {
                "id": str(f.get("properties", {}).get("id", "")),
                "name": str(f.get("properties", {}).get("name", "")),
                "type": str(f.get("properties", {}).get("type", "")),
                "node": str(f.get("properties", {}).get("node", "")),
                "lonlat": f.get("geometry", {}).get("coordinates", []),
            }
            for f in facilities_geojson.get("features", [])
        ]

        return {
            "mode": "deterministic",
            "tools_used": ["get_road_graph", "multi_source_dijkstra", "compute_nearest_facilities"],
            "status": "completed",
            "input_summary": {
                "blocked_roads": len(state.blocked_road_ids),
                "buildings": len(state.building_exposures),
            },
            "output_summary": {
                "isolated_buildings": len(state.cutoff_building_ids),
                "depot_nodes": len(spatial_res["depot_nodes"]),
                "facilities_indexed": len(state.facilities),
            },
            "notes": "Isolated clusters without road reach flagged for boat or air mobility.",
        }
