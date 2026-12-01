"""Nearest critical facility lookup by road network distance.

Purpose:
    Compute the nearest reachable hospital, shelter, police station, fire
    station, and clinic from every road graph node via multi-source Dijkstra
    over passable road segments.

Inputs/Outputs:
    - compute_nearest_facilities(graph, facilities_geojson) -> dict[str, dict[str, Any]]

Conventions & Units:
    - Road lengths in metres (_m), travel times in seconds (_s).
"""

from __future__ import annotations

from typing import Any

from backend.app.spatial.network import RoadGraph

TRACKED_FACILITY_TYPES = ("hospital", "shelter", "police", "fire", "clinic")


def compute_nearest_facilities(
    graph: RoadGraph,
    facilities_geojson: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Compute nearest reachable facility of each tracked type from every graph node."""
    by_type: dict[str, list[dict[str, Any]]] = {t: [] for t in TRACKED_FACILITY_TYPES}
    node_to_facilities: dict[tuple[str, str], dict[str, Any]] = {}

    for feat in facilities_geojson.get("features", []):
        props = feat.get("properties", {})
        ftype = str(props.get("facility_type", "")).lower()
        if ftype not in by_type:
            continue
        coords = feat.get("geometry", {}).get("coordinates", [0.0, 0.0])
        node_id = str(props.get("nearest_node") or "")
        if not node_id or node_id not in graph.node_coords:
            node_id, _ = graph.nearest_node(float(coords[0]), float(coords[1]))
        entry = {
            "facility_id": str(props.get("id", "")),
            "name": str(props.get("name", "")),
            "facility_type": ftype,
            "node_id": node_id,
            "lonlat": [float(coords[0]), float(coords[1])],
        }
        by_type[ftype].append(entry)
        node_to_facilities.setdefault((ftype, node_id), entry)

    per_node: dict[str, dict[str, Any]] = {
        nid: {} for nid in sorted(graph.node_coords.keys())
    }

    for ftype, items in by_type.items():
        if not items:
            for node_entry in per_node.values():
                node_entry[ftype] = None
            continue
        source_nodes = [item["node_id"] for item in items]
        reach = graph.multi_source_dijkstra(source_nodes)
        for nid, node_entry in per_node.items():
            info = reach.get(nid)
            if info is None:
                node_entry[ftype] = None
            else:
                src_node = info["nearest_source"]
                fac = node_to_facilities[(ftype, src_node)]
                node_entry[ftype] = {
                    "facility_id": fac["facility_id"],
                    "name": fac["name"],
                    "node_id": src_node,
                    "road_length_m": info["length_m"],
                    "travel_time_s": info["travel_time_s"],
                }

    return per_node
