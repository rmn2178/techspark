"""Resource-to-zone assignment via linear sum assignment under mobility and capacity constraints.

Purpose:
    Assign available emergency response units to ranked priority zones using
    ``scipy.optimize.linear_sum_assignment`` (Hungarian algorithm) while
    enforcing mobility compatibility (road units cannot serve isolated or
    heavily inundated zones and never traverse blocked roads), tracking
    capacity coverage, and emitting deterministic template rationales.

Responsibilities:
    - Build an ``(n_units, n_zones)`` cost matrix seeded with ``INFEASIBLE_COST``
      for disallowed or unreachable unit-zone pairs.
    - Balance zone priority score, travel ETA, capacity shortfall, and mobility
      matching (reserving boats/air for cut-off clusters).
    - Filter out infeasible matches after solving and attach explicit
      per-assignment ``constraint_checks`` and ``template_rationale`` strings.

Inputs/Outputs:
    - ``assign_resources(zones, resources, spatial_result, roads_geojson, blocked_road_ids)``
      -> ``dict[str, Any]`` with keys ``assignments``, ``unassigned_units``, and ``summary``.

Units & Conventions:
    - Route lengths in metres (``route_length_m``), ETAs in minutes (``eta_min``).
    - Capacities and exposed populations are integer headcounts (people).
    - Every assignment carries explicit ``constraint_checks`` and a labelled
      ``[template]`` rationale before optional Gemini rephrasing.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from backend.app.planning.routing import compute_unit_route
from backend.app.spatial.network import get_road_graph

# Large finite sentinel used in the Hungarian cost matrix for disallowed pairs;
# finite (not inf) so scipy.optimize.linear_sum_assignment always finds a total
# matching from which infeasible edges (>= 0.5 * INFEASIBLE_COST) are filtered.
INFEASIBLE_COST = 1_000_000.0


def assign_resources(
    zones: list[dict[str, Any]],
    resources: dict[str, Any] | list[dict[str, Any]],
    spatial_result: dict[str, Any],
    roads_geojson: dict[str, Any],
    blocked_road_ids: list[str] | set[str] | frozenset[str],
) -> dict[str, Any]:
    """Solve optimal one-to-one unit-to-zone assignment respecting mobility and capacity.

    Args:
        zones: Ranked priority zone dicts from ``score_priority_zones``.
        resources: Either a dict with a ``"units"`` list or a list of unit dicts.
        spatial_result: Output of ``SpatialReasonerAgent`` (accepted for pipeline
            interface consistency).
        roads_geojson: GeoJSON ``FeatureCollection`` of road segments.
        blocked_road_ids: Collection of flood-blocked road IDs excluded from routing.

    Returns:
        Dictionary with keys:
            - ``assignments``: Sorted list of feasible unit-to-zone assignments.
            - ``unassigned_units``: Units not assigned to any feasible zone.
            - ``summary``: Aggregate counts (assigned, unassigned, zones covered,
              and total assigned people capacity).
    """
    units = list(resources["units"]) if isinstance(resources, dict) else list(resources)
    blocked_set = frozenset(blocked_road_ids)
    graph = get_road_graph(roads_geojson, blocked_road_ids=blocked_set)

    if not units or not zones:
        return {
            "assignments": [],
            "unassigned_units": [
                {
                    "unit_id": str(u["id"]),
                    "unit_name": str(u["name"]),
                    "mobility": str(u["mobility"]),
                    "reason": "no_priority_zones" if not zones else "no_units",
                }
                for u in units
            ],
            "summary": {
                "assigned_count": 0,
                "unassigned_count": len(units),
                "zones_covered": 0,
                "zones_total": len(zones),
                "total_assigned_capacity_people": 0,
            },
        }

    n_units = len(units)
    n_zones = len(zones)
    cost_matrix = np.full((n_units, n_zones), INFEASIBLE_COST, dtype=np.float64)
    route_cache: dict[tuple[int, int], dict[str, Any]] = {}

    for i, unit in enumerate(units):
        mobility = str(unit["mobility"])
        cap = int(unit["capacity_people"])
        for j, zone in enumerate(zones):
            allowed = zone.get("required_mobility", ["road", "boat", "air"])
            if mobility not in allowed:
                continue
            route = compute_unit_route(unit, zone, graph)
            if route is None:
                continue
            # Defensive double-check: guarantee no returned road edge is blocked
            # even if a cached graph or corridor helper ever drifted.
            if any(eid in blocked_set for eid in route["edge_ids"]):
                continue

            route_cache[(i, j)] = route
            score = float(zone.get("total_score", 0.0))
            exposed_people = max(1, int(zone.get("exposed_people_estimate", 1)))
            shortfall_frac = max(0.0, (exposed_people - cap) / float(exposed_people))

            # Prefer matching road units to road-accessible zones so scarce
            # boat/air assets remain available for isolated or flooded clusters.
            mobility_bonus = 0.0
            if mobility == "boat" and (zone.get("isolated") or "road" not in allowed):
                mobility_bonus = -12.0
            elif mobility == "road" and "road" in allowed:
                mobility_bonus = -8.0

            # Lower cost is better: strongly reward high-priority zones (-100*score)
            # while penalising long ETAs (+2/min) and unmet headcount (+15*shortfall).
            cost = (
                -100.0 * score
                + 2.0 * float(route["eta_min"])
                + 15.0 * shortfall_frac
                + mobility_bonus
            )
            cost_matrix[i, j] = cost

    row_ind, col_ind = linear_sum_assignment(cost_matrix)

    assignments: list[dict[str, Any]] = []
    assigned_unit_indices: set[int] = set()
    assigned_zone_ids: set[str] = set()

    for r_idx, c_idx in zip(row_ind.tolist(), col_ind.tolist(), strict=False):
        # Skip dummy matches forced onto INFEASIBLE_COST cells by the rectangular solver.
        if cost_matrix[r_idx, c_idx] >= INFEASIBLE_COST * 0.5:
            continue
        unit = units[r_idx]
        zone = zones[c_idx]
        route = route_cache[(r_idx, c_idx)]
        assigned_unit_indices.add(r_idx)
        assigned_zone_ids.add(str(zone["zone_id"]))

        cap_people = int(unit["capacity_people"])
        exp_people = int(zone.get("exposed_people_estimate", 0))
        no_blocked = not any(eid in blocked_set for eid in route["edge_ids"])
        mobility_ok = str(unit["mobility"]) in zone.get(
            "required_mobility", ["road", "boat", "air"]
        )
        capacity_covers_all = cap_people >= exp_people

        rationale = (
            f"[template] Assigned {unit['name']} ({unit['mobility']}, capacity {cap_people}) "
            f"from depot {unit['depot_id']} to {zone['zone_id']} (rank #{zone.get('rank', c_idx + 1)}, "
            f"score {zone['total_score']:.3f}, est. {exp_people} exposed people) via "
            f"{route['corridor_mode'].replace('_', ' ')} ({route['route_length_m']:.0f} m, "
            f"ETA {route['eta_min']:.2f} min)."
        )

        assignments.append(
            {
                "unit_id": str(unit["id"]),
                "unit_name": str(unit["name"]),
                "mobility": str(unit["mobility"]),
                "zone_id": str(zone["zone_id"]),
                "from_depot": str(unit["depot_id"]),
                "route_geojson": route["route_geojson"],
                "route_length_m": float(route["route_length_m"]),
                "eta_min": float(route["eta_min"]),
                "edge_ids": list(route["edge_ids"]),
                "capacity_people": cap_people,
                "exposed_people": exp_people,
                "constraint_checks": {
                    "no_double_assignment": True,
                    "mobility_compatible": bool(mobility_ok),
                    "no_blocked_edges_used": bool(no_blocked),
                    "capacity_positive": cap_people > 0,
                    "capacity_covers_full_demand": bool(capacity_covers_all),
                },
                "template_rationale": rationale,
            }
        )

    assignments.sort(key=lambda a: a["zone_id"])

    unassigned_units: list[dict[str, Any]] = []
    for idx, unit in enumerate(units):
        if idx not in assigned_unit_indices:
            unassigned_units.append(
                {
                    "unit_id": str(unit["id"]),
                    "unit_name": str(unit["name"]),
                    "mobility": str(unit["mobility"]),
                    "from_depot": str(unit["depot_id"]),
                    "capacity_people": int(unit["capacity_people"]),
                    "reason": "no_feasible_unassigned_zone",
                }
            )

    _ = spatial_result  # accepted for pipeline interface consistency

    return {
        "assignments": assignments,
        "unassigned_units": unassigned_units,
        "summary": {
            "assigned_count": len(assignments),
            "unassigned_count": len(unassigned_units),
            "zones_covered": len(assigned_zone_ids),
            "zones_total": len(zones),
            "total_assigned_capacity_people": sum(
                a["capacity_people"] for a in assignments
            ),
        },
    }
