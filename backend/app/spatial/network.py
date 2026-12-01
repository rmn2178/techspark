"""Pure-Python road network graph with travel-time weights and Dijkstra routing.

Purpose:
    Build a weighted undirected road graph from ``roads.geojson`` without
    requiring external graph libraries, cached by
    ``(roads_signature, blocked_road_ids)``. Supports single-pair shortest
    paths and multi-source Dijkstra from staging depots or facilities.

Responsibilities:
    - Parse GeoJSON ``LineString`` features into bidirectional ``RoadEdge``
      adjacency lists while excluding flood-blocked edges.
    - Project all graph nodes onto a centred ``LocalTangentPlane`` for fast
      metric nearest-node snapping.
    - Compute fastest travel-time paths (single-pair and multi-source) and
      stitch clean, deduplicated GeoJSON coordinate polylines.
    - Cache constructed graphs in a bounded LRU cache keyed by content hash.

Inputs/Outputs:
    - ``RoadGraph(node_coords, edges, blocked_edge_ids)``
    - ``get_road_graph(roads_geojson, blocked_road_ids=None)`` -> ``RoadGraph``
    - ``RoadGraph.shortest_path(start_node, end_node)`` -> ``dict[str, Any] | None``
    - ``RoadGraph.multi_source_dijkstra(depot_nodes)`` -> ``dict[str, dict[str, Any]]``
    - ``RoadGraph.nearest_node(lon_deg, lat_deg)`` -> ``tuple[str, float]``

Units & Conventions:
    - Edge weights are travel times in seconds (``_s``) derived from
      ``length_m`` (metres) and ``speed_kmh`` (kilometres per hour).
    - Coordinates follow RFC 7946 ``[lon, lat]``; metric distances use
      ``LocalTangentPlane`` in metres.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Any

from backend.app.core.cache import BoundedCache, compute_content_hash
from backend.app.geo.crs import LocalTangentPlane


@dataclass(frozen=True)
class RoadEdge:
    """Directed view of an undirected road segment in the network.

    Attributes:
        road_id: Unique road segment identifier matching ``roads.geojson``.
        u: Origin node identifier for this directed traversal.
        v: Destination node identifier for this directed traversal.
        name: Human-readable street or corridor name.
        road_class: Road hierarchy class (e.g. ``"primary"``, ``"secondary"``).
        length_m: Segment length in metres.
        speed_kmh: Assumed vehicle travel speed in km/h.
        travel_time_s: Traversal cost in seconds (``length_m / (speed_kmh / 3.6)``).
        coordinates_lonlat: Ordered polyline vertices ``((lon, lat), ...)`` from ``u`` to ``v``.
    """

    road_id: str
    u: str
    v: str
    name: str
    road_class: str
    length_m: float
    speed_kmh: float
    travel_time_s: float
    coordinates_lonlat: tuple[tuple[float, float], ...]


class RoadGraph:
    """Weighted undirected road network supporting Dijkstra shortest-path queries."""

    def __init__(
        self,
        node_coords: dict[str, tuple[float, float]],
        edges: list[RoadEdge],
        blocked_edge_ids: frozenset[str] = frozenset(),
    ) -> None:
        """Initialize the adjacency list and metric node lookup table.

        Args:
            node_coords: Mapping of ``node_id`` -> ``(lon_deg, lat_deg)``.
            edges: Undirected road edges (each non-blocked edge is inserted in
                both directions).
            blocked_edge_ids: Road IDs omitted from the active adjacency list.
        """
        self.node_coords: dict[str, tuple[float, float]] = dict(node_coords)
        self.blocked_edge_ids: frozenset[str] = frozenset(blocked_edge_ids)
        self.edges: list[RoadEdge] = list(edges)
        self.adj: dict[str, list[RoadEdge]] = {n: [] for n in self.node_coords}

        for edge in self.edges:
            if edge.road_id in self.blocked_edge_ids:
                continue
            self.adj.setdefault(edge.u, []).append(edge)
            # Store the reversed polyline on the reverse directed edge so path
            # coordinate stitching always walks strictly forward from u -> v.
            rev = RoadEdge(
                road_id=edge.road_id,
                u=edge.v,
                v=edge.u,
                name=edge.name,
                road_class=edge.road_class,
                length_m=edge.length_m,
                speed_kmh=edge.speed_kmh,
                travel_time_s=edge.travel_time_s,
                coordinates_lonlat=tuple(reversed(edge.coordinates_lonlat)),
            )
            self.adj.setdefault(edge.v, []).append(rev)

        if self.node_coords:
            lats = [c[1] for c in self.node_coords.values()]
            lons = [c[0] for c in self.node_coords.values()]
            self._ltp = LocalTangentPlane(sum(lats) / len(lats), sum(lons) / len(lons))
            self._node_en: dict[str, tuple[float, float]] = {
                nid: self._ltp.latlon_to_en(lat, lon)
                for nid, (lon, lat) in self.node_coords.items()
            }
        else:
            self._ltp = LocalTangentPlane(0.0, 0.0)
            self._node_en = {}

    @classmethod
    def from_geojson(
        cls,
        roads_geojson: dict[str, Any],
        blocked_road_ids: set[str] | frozenset[str] | list[str] | None = None,
    ) -> RoadGraph:
        """Construct a ``RoadGraph`` from a GeoJSON ``FeatureCollection`` of road ``LineString``s.

        Args:
            roads_geojson: GeoJSON ``FeatureCollection`` of road features.
            blocked_road_ids: Optional collection of road IDs to exclude from routing.

        Returns:
            Initialized ``RoadGraph`` instance.
        """
        blocked = frozenset(blocked_road_ids or ())
        node_coords: dict[str, tuple[float, float]] = {}
        edges: list[RoadEdge] = []

        for idx, feat in enumerate(roads_geojson.get("features", [])):
            props = feat.get("properties", {})
            geom = feat.get("geometry", {})
            coords_raw = geom.get("coordinates", [])
            if len(coords_raw) < 2:
                continue

            coords = tuple((float(pt[0]), float(pt[1])) for pt in coords_raw)
            road_id = str(props.get("id") or f"R-{idx:04d}")
            u = str(props.get("u") or f"N-{road_id}-0")
            v = str(props.get("v") or f"N-{road_id}-1")

            node_coords.setdefault(u, coords[0])
            node_coords.setdefault(v, coords[-1])

            length_m = float(props.get("length_m", 0.0))
            if length_m <= 0.0:
                # Fallback to straight-line metric distance when length_m is absent.
                ltp = LocalTangentPlane(coords[0][1], coords[0][0])
                e1, n1 = ltp.latlon_to_en(coords[0][1], coords[0][0])
                e2, n2 = ltp.latlon_to_en(coords[-1][1], coords[-1][0])
                length_m = max(1.0, math.hypot(e2 - e1, n2 - n1))

            speed_kmh = max(1.0, float(props.get("speed_kmh", 30.0)))
            speed_mps = speed_kmh * (1000.0 / 3600.0)
            travel_time_s = length_m / speed_mps

            edges.append(
                RoadEdge(
                    road_id=road_id,
                    u=u,
                    v=v,
                    name=str(props.get("name", road_id)),
                    road_class=str(props.get("road_class", "secondary")),
                    length_m=length_m,
                    speed_kmh=speed_kmh,
                    travel_time_s=travel_time_s,
                    coordinates_lonlat=coords,
                )
            )

        return cls(node_coords=node_coords, edges=edges, blocked_edge_ids=blocked)

    def nearest_node(self, lon_deg: float, lat_deg: float) -> tuple[str, float]:
        """Return ``(node_id, distance_m)`` of the closest road node to ``(lon_deg, lat_deg)``.

        Args:
            lon_deg: Query longitude in WGS84 degrees.
            lat_deg: Query latitude in WGS84 degrees.

        Returns:
            Tuple of ``(nearest_node_id, metric_distance_m)``.

        Raises:
            ValueError: If the graph contains no nodes.
        """
        if not self._node_en:
            raise ValueError("RoadGraph contains no nodes")
        qe, qn = self._ltp.latlon_to_en(lat_deg, lon_deg)
        best_id = ""
        best_dist = float("inf")
        for nid, (ne, nn) in self._node_en.items():
            d = math.hypot(ne - qe, nn - qn)
            if d < best_dist:
                best_dist = d
                best_id = nid
        return best_id, float(best_dist)

    def shortest_path(self, start_node: str, end_node: str) -> dict[str, Any] | None:
        """Compute the fastest road path (by ``travel_time_s``) between two nodes.

        Args:
            start_node: Origin node identifier.
            end_node: Destination node identifier.

        Returns:
            Dictionary with ``nodes``, ``edge_ids``, ``travel_time_s``,
            ``length_m``, and ``coordinates_lonlat``, or ``None`` if unreachable.
        """
        if start_node not in self.node_coords or end_node not in self.node_coords:
            return None
        if start_node == end_node:
            lon, lat = self.node_coords[start_node]
            return {
                "nodes": [start_node],
                "edge_ids": [],
                "travel_time_s": 0.0,
                "length_m": 0.0,
                "coordinates_lonlat": [[lon, lat]],
            }

        dist_s: dict[str, float] = {start_node: 0.0}
        prev_edge: dict[str, RoadEdge] = {}
        heap: list[tuple[float, str]] = [(0.0, start_node)]

        while heap:
            cur_t, u = heapq.heappop(heap)
            # Lazy-deletion guard: skip stale heap entries superseded by a shorter path.
            if cur_t > dist_s.get(u, float("inf")):
                continue
            if u == end_node:
                break
            for edge in self.adj.get(u, ()):
                nt = cur_t + edge.travel_time_s
                if nt < dist_s.get(edge.v, float("inf")):
                    dist_s[edge.v] = nt
                    prev_edge[edge.v] = edge
                    heapq.heappush(heap, (nt, edge.v))

        if end_node not in dist_s:
            return None

        rev_edges: list[RoadEdge] = []
        cur = end_node
        while cur != start_node:
            e = prev_edge[cur]
            rev_edges.append(e)
            cur = e.u
        path_edges = list(reversed(rev_edges))

        nodes = [start_node] + [e.v for e in path_edges]
        edge_ids = [e.road_id for e in path_edges]
        total_length_m = sum(e.length_m for e in path_edges)

        coords: list[list[float]] = []
        for idx, edge in enumerate(path_edges):
            pts = list(edge.coordinates_lonlat)
            # Drop the shared junction vertex on subsequent edges to avoid duplicate points.
            if idx > 0 and pts:
                pts = pts[1:]
            coords.extend([[round(p[0], 7), round(p[1], 7)] for p in pts])

        return {
            "nodes": nodes,
            "edge_ids": edge_ids,
            "travel_time_s": round(dist_s[end_node], 2),
            "length_m": round(total_length_m, 1),
            "coordinates_lonlat": coords,
        }

    def multi_source_dijkstra(
        self, depot_nodes: list[str]
    ) -> dict[str, dict[str, Any]]:
        """Run multi-source Dijkstra from all ``depot_nodes`` simultaneously.

        Args:
            depot_nodes: List of starting node IDs (e.g. staging depots or facilities).

        Returns:
            Mapping of each reachable ``node_id`` -> dict containing
            ``nearest_source``, ``travel_time_s``, ``length_m``, ``path_nodes``,
            and ``edge_ids``. Unreachable nodes are omitted.
        """
        valid_sources = [n for n in depot_nodes if n in self.node_coords]
        if not valid_sources:
            return {}

        dist_s: dict[str, float] = {}
        dist_m: dict[str, float] = {}
        origin: dict[str, str] = {}
        prev_edge: dict[str, RoadEdge] = {}
        heap: list[tuple[float, str]] = []

        # Seed all depots at t = 0 so a single Dijkstra pass partitions the
        # network by fastest reachable source in O((V + E) log V).
        for src in valid_sources:
            dist_s[src] = 0.0
            dist_m[src] = 0.0
            origin[src] = src
            heapq.heappush(heap, (0.0, src))

        while heap:
            cur_t, u = heapq.heappop(heap)
            if cur_t > dist_s.get(u, float("inf")):
                continue
            for edge in self.adj.get(u, ()):
                nt = cur_t + edge.travel_time_s
                if nt < dist_s.get(edge.v, float("inf")):
                    dist_s[edge.v] = nt
                    dist_m[edge.v] = dist_m[u] + edge.length_m
                    origin[edge.v] = origin[u]
                    prev_edge[edge.v] = edge
                    heapq.heappush(heap, (nt, edge.v))

        result: dict[str, dict[str, Any]] = {}
        for node, t_s in dist_s.items():
            rev_edges: list[RoadEdge] = []
            cur = node
            while cur in prev_edge:
                e = prev_edge[cur]
                rev_edges.append(e)
                cur = e.u
            path_edges = list(reversed(rev_edges))
            path_nodes = [origin[node]] + [e.v for e in path_edges]
            result[node] = {
                "nearest_source": origin[node],
                "travel_time_s": round(t_s, 2),
                "length_m": round(dist_m[node], 1),
                "path_nodes": path_nodes,
                "edge_ids": [e.road_id for e in path_edges],
            }
        return result

    def stats(self) -> dict[str, int]:
        """Return summary counts of nodes, total edges, active edges, and blocked edges.

        Returns:
            Dictionary with keys ``node_count``, ``total_edges``,
            ``active_edges``, and ``blocked_edges``.
        """
        active_edges = sum(1 for e in self.edges if e.road_id not in self.blocked_edge_ids)
        return {
            "node_count": len(self.node_coords),
            "total_edges": len(self.edges),
            "active_edges": active_edges,
            "blocked_edges": len(self.edges) - active_edges,
        }


_GRAPH_CACHE: BoundedCache[RoadGraph] = BoundedCache(max_items=32)


def get_road_graph(
    roads_geojson: dict[str, Any],
    blocked_road_ids: set[str] | frozenset[str] | list[str] | None = None,
) -> RoadGraph:
    """Return a cached ``RoadGraph`` keyed by roads content and sorted blocked road IDs.

    Args:
        roads_geojson: GeoJSON ``FeatureCollection`` of road features.
        blocked_road_ids: Optional collection of blocked road IDs.

    Returns:
        Cached or newly constructed ``RoadGraph`` instance.
    """
    blocked_sorted = sorted(set(blocked_road_ids or ()))
    key = compute_content_hash(
        {
            "n_features": len(roads_geojson.get("features", [])),
            "road_ids": [
                str(f.get("properties", {}).get("id", ""))
                for f in roads_geojson.get("features", [])
            ],
            "blocked": blocked_sorted,
        }
    )
    cached = _GRAPH_CACHE.get(key)
    if cached is not None:
        return cached
    graph = RoadGraph.from_geojson(roads_geojson, blocked_road_ids=blocked_sorted)
    _GRAPH_CACHE.set(key, graph)
    return graph
