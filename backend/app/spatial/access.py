"""Spatial accessibility analysis and isolated cluster detection.

Purpose:
    Combine the blocked road network, staging depots, critical facilities, and
    building exposure assessments to identify road-isolated buildings/clusters
    and recommend required response mobility modes (road vs boat/air).

Inputs/Outputs:
    - run_spatial_analysis(roads_geojson, facilities_geojson, road_statuses, building_exposures)
      -> dict[str, Any] with keys:
         blocked_road_ids, isolated_building_ids, building_access,
         nearest_facilities, graph_stats.

Conventions & Units:
    - Distances in metres (_m), travel times in seconds (_s).
    - Isolated clusters (no passable road path from depots) are explicitly
      flagged as requiring 'boat' or 'air' mobility.
"""

from __future__ import annotations

from typing import Any

from backend.app.spatial.facilities import compute_nearest_facilities
from backend.app.spatial.network import get_road_graph


def _extract_depot_nodes(
    facilities_geojson: dict[str, Any], valid_nodes: set[str]
) -> list[str]:
    """Identify staging depot road nodes from facilities_geojson."""
    depots: list[str] = []
    fallbacks: list[str] = []
    for feat in facilities_geojson.get("features", []):
        props = feat.get("properties", {})
        node_id = str(props.get("nearest_node") or "")
        if node_id not in valid_nodes:
            continue
        ftype = str(props.get("facility_type", "")).lower()
        if ftype == "depot":
            depots.append(node_id)
        elif ftype in {"hospital", "fire"}:
            fallbacks.append(node_id)
    if depots:
        return sorted(set(depots))
    if fallbacks:
        return sorted(set(fallbacks))
    return sorted(valid_nodes)[:1]


def run_spatial_analysis(
    roads_geojson: dict[str, Any],
    facilities_geojson: dict[str, Any],
    road_statuses: list[dict[str, Any]],
    building_exposures: list[dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate road accessibility from depots, nearest facilities, and isolated buildings."""
    blocked_road_ids = sorted(
        {str(r["road_id"]) for r in road_statuses if bool(r.get("blocked"))}
    )
    graph = get_road_graph(roads_geojson, blocked_road_ids=blocked_road_ids)
    depot_nodes = _extract_depot_nodes(
        facilities_geojson, set(graph.node_coords.keys())
    )
    depot_reach = graph.multi_source_dijkstra(depot_nodes)
    nearest_facilities = compute_nearest_facilities(graph, facilities_geojson)

    building_access: list[dict[str, Any]] = []
    isolated_building_ids: list[str] = []

    for bldg in building_exposures:
        bid = str(bldg["building_id"])
        lon, lat = bldg["centroid_lonlat"]
        node_id, snap_dist_m = graph.nearest_node(float(lon), float(lat))
        reach_info = depot_reach.get(node_id)
        exposure = str(bldg.get("inundation_exposure", "none"))

        road_accessible = reach_info is not None
        # Building is isolated if no road path exists from any staging depot
        isolated = not road_accessible
        if isolated:
            isolated_building_ids.append(bid)

        if isolated or exposure == "inundated":
            required_mobility = ["boat", "air"]
        elif exposure == "major":
            required_mobility = ["boat", "road", "air"]
        else:
            required_mobility = ["road"]

        building_access.append(
            {
                "building_id": bid,
                "nearest_node": node_id,
                "node_snap_distance_m": round(snap_dist_m, 1),
                "road_accessible": road_accessible,
                "isolated": isolated,
                "nearest_depot_node": (
                    reach_info["nearest_source"] if reach_info else None
                ),
                "depot_road_length_m": (
                    reach_info["length_m"] if reach_info else None
                ),
                "depot_travel_time_s": (
                    reach_info["travel_time_s"] if reach_info else None
                ),
                "required_mobility": required_mobility,
                "nearest_facilities": nearest_facilities.get(node_id, {}),
            }
        )

    stats = graph.stats()
    stats["depot_node_count"] = len(depot_nodes)
    stats["reachable_nodes_from_depots"] = len(depot_reach)
    stats["isolated_nodes_count"] = stats["node_count"] - len(depot_reach)

    return {
        "blocked_road_ids": blocked_road_ids,
        "depot_nodes": depot_nodes,
        "isolated_building_ids": sorted(isolated_building_ids),
        "building_access": building_access,
        "nearest_facilities": nearest_facilities,
        "graph_stats": stats,
    }
