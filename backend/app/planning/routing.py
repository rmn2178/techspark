"""Deterministic route geometry (GeoJSON LineString) and ETA computation.

Purpose:
    Compute response unit routes from staging depots to priority zones:
    - Road units follow passable shortest paths on RoadGraph (excluding blocked edges).
    - Boat and air units follow direct metric water/air corridors.

Inputs/Outputs:
    - compute_unit_route(unit, zone, graph) -> dict[str, Any] | None
      Returns route_geojson (LineString), route_length_m, eta_min, edge_ids,
      and corridor_mode ('road' | 'water_corridor' | 'air_corridor').

Conventions & Units:
    - Route lengths in metres (_m), ETAs in minutes (eta_min), speeds in km/h.
    - GeoJSON coordinates follow RFC 7946 [lon, lat].
"""

from __future__ import annotations

from typing import Any

from backend.app.geo.crs import distance_m
from backend.app.spatial.network import RoadGraph


def compute_unit_route(
    unit: dict[str, Any],
    zone: dict[str, Any],
    graph: RoadGraph,
) -> dict[str, Any] | None:
    """Compute GeoJSON LineString route and deterministic ETA for a unit-to-zone pair."""
    mobility = str(unit["mobility"])
    speed_kmh = max(1.0, float(unit["speed_kmh"]))
    speed_mps = speed_kmh * (1000.0 / 3600.0)
    depot_lon, depot_lat = float(unit["depot_lonlat"][0]), float(unit["depot_lonlat"][1])
    zone_lon, zone_lat = float(zone["centroid_lonlat"][0]), float(zone["centroid_lonlat"][1])

    if mobility == "road":
        if bool(zone.get("isolated")) or "road" not in zone.get("required_mobility", ["road"]):
            return None
        target_node = str(zone.get("nearest_node") or "")
        if not target_node or target_node not in graph.node_coords:
            target_node, _ = graph.nearest_node(zone_lon, zone_lat)
        start_node = str(unit["depot_node"])
        path = graph.shortest_path(start_node, target_node)
        if path is None:
            return None

        length_m = float(path["length_m"])
        # Use road-network travel time bounded below by unit speed
        travel_s = max(float(path["travel_time_s"]), length_m / speed_mps)
        eta_min = round(travel_s / 60.0, 2)
        coords = list(path["coordinates_lonlat"])
        if len(coords) == 1:
            coords.append([round(zone_lon, 7), round(zone_lat, 7)])
        return {
            "corridor_mode": "road",
            "route_geojson": {"type": "LineString", "coordinates": coords},
            "route_length_m": round(length_m, 1),
            "eta_min": eta_min,
            "edge_ids": list(path["edge_ids"]),
            "nodes": list(path["nodes"]),
        }

    # Direct corridor for boat or air units
    length_m = distance_m(depot_lat, depot_lon, zone_lat, zone_lon)
    eta_min = round((length_m / speed_mps) / 60.0, 2)
    mid_lon = round((depot_lon + zone_lon) / 2.0, 7)
    mid_lat = round((depot_lat + zone_lat) / 2.0, 7)
    coords = [
        [round(depot_lon, 7), round(depot_lat, 7)],
        [mid_lon, mid_lat],
        [round(zone_lon, 7), round(zone_lat, 7)],
    ]
    return {
        "corridor_mode": "water_corridor" if mobility == "boat" else "air_corridor",
        "route_geojson": {"type": "LineString", "coordinates": coords},
        "route_length_m": round(length_m, 1),
        "eta_min": eta_min,
        "edge_ids": [],
        "nodes": [],
    }
