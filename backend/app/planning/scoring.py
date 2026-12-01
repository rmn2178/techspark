"""Priority zone clustering, weighted multi-factor scoring, and weight sensitivity analysis.

Purpose:
    Cluster flood-exposed buildings and georeferenced UAV detections into
    spatial priority zones, compute deterministic weighted normalised scores
    from ``configs/scoring.yaml`` with explicit per-factor contributions, and
    generate a sensitivity note showing which weight perturbation alters top
    ranks.

Responsibilities:
    - Partition exposed buildings, UAV detections, and critical facilities into
      uniform metric grid cells on a centred ``LocalTangentPlane``.
    - Compute five normalised factors in ``[0.0, 1.0]``: ``exposed_people``,
      ``exposure_severity``, ``critical_facilities``, ``accessibility_cutoff``,
      and ``detection_confidence``.
    - Determine required unit mobility (``["boat", "air"]`` for isolated or
      heavily inundated clusters vs. ``["road", "boat", "air"]`` otherwise).
    - Perform single-factor +/-``perturbation_delta`` sensitivity analysis to
      verify rank stability of the top-2 zones.

Inputs/Outputs:
    - ``score_priority_zones(building_exposures, detections, facilities_geojson, spatial_result, assumptions, cfg=None)`` -> ``list[dict[str, Any]]``

Units & Conventions:
    - Grid clustering cell size in metres (``_m``) on ``LocalTangentPlane``.
    - Factor contributions sum to ``total_score`` in ``[0.0, 1.0]``.
    - Exposed people counts are explicitly assumption-based (derived from
      ``assumptions.json`` occupancy-per-floor and exposure multipliers).
"""

from __future__ import annotations

import math
from typing import Any

from backend.app.core.config import load_yaml_config
from backend.app.geo.crs import LocalTangentPlane

# Monotonic severity weights mapping discrete inundation_exposure tiers to [0, 1].
SEVERITY_WEIGHTS: dict[str, float] = {
    "none": 0.0,
    "minor": 0.35,
    "major": 0.70,
    "inundated": 1.00,
}

CRITICAL_FACILITY_TYPES = frozenset({"hospital", "shelter", "clinic", "fire", "police"})


def _extract_detection_point(det: dict[str, Any]) -> tuple[float, float, str, float] | None:
    """Extract ``(lon, lat, cls, confidence)`` from a flat detection dict or GeoJSON Feature.

    Args:
        det: Detection object in GeoJSON Feature format, flat ``lon_deg``/``lat_deg``
            format, or ``lonlat`` tuple format.

    Returns:
        Tuple ``(lon_deg, lat_deg, class_name, confidence)`` or ``None`` if no
        valid coordinates are present.
    """
    if "geometry" in det and isinstance(det["geometry"], dict):
        coords = det["geometry"].get("coordinates", [])
        props = det.get("properties", {})
        if len(coords) >= 2:
            return (
                float(coords[0]),
                float(coords[1]),
                str(props.get("class", props.get("cls", "object"))),
                float(props.get("confidence", 0.5)),
            )
        return None
    if "lon_deg" in det and "lat_deg" in det:
        return (
            float(det["lon_deg"]),
            float(det["lat_deg"]),
            str(det.get("class", det.get("cls", "object"))),
            float(det.get("confidence", 0.5)),
        )
    if "lonlat" in det and len(det["lonlat"]) >= 2:
        return (
            float(det["lonlat"][0]),
            float(det["lonlat"][1]),
            str(det.get("class", det.get("cls", "object"))),
            float(det.get("confidence", 0.5)),
        )
    return None


def _compute_sensitivity_note(
    zones: list[dict[str, Any]],
    weights: dict[str, float],
    delta: float,
) -> str:
    """Determine which single-factor weight perturbation (``+/- delta``) alters top-2 ranks.

    When perturbing one factor weight by ``+/- delta``, all remaining weights
    are rescaled proportionally so the perturbed vector still sums to 1.0.

    Args:
        zones: Ranked list of priority zone dicts (must already be sorted by rank).
        weights: Baseline factor weights summing to 1.0.
        delta: Single-factor perturbation step size (e.g. ``0.10``).

    Returns:
        Human-readable sensitivity summary sentence attached to each zone.
    """
    if len(zones) < 2:
        return "Only one priority zone identified; rank order is invariant to weight changes."

    baseline_top2 = (zones[0]["zone_id"], zones[1]["zone_id"])
    flips: list[str] = []

    for factor, base_w in weights.items():
        for direction, sign in (("+", 1.0), ("-", -1.0)):
            new_w = max(0.0, base_w + sign * delta)
            rem_base = sum(w for k, w in weights.items() if k != factor)
            if rem_base <= 0.0:
                continue
            # Proportionally rescale remaining weights so sum(perturbed) == 1.0.
            scale = (1.0 - new_w) / rem_base
            perturbed = {
                k: (new_w if k == factor else w * scale) for k, w in weights.items()
            }
            rescored = sorted(
                zones,
                key=lambda z: (
                    -sum(
                        perturbed[k] * float(z["factor_values"][k]) for k in perturbed
                    ),
                    z["zone_id"],
                ),
            )
            new_top2 = (rescored[0]["zone_id"], rescored[1]["zone_id"])
            if new_top2 != baseline_top2:
                flips.append(
                    f"{factor} {direction}{delta:.2f} promotes {new_top2[0]} above {baseline_top2[0]}"
                    if new_top2[0] != baseline_top2[0]
                    else f"{factor} {direction}{delta:.2f} changes #2 to {new_top2[1]}"
                )
                break

    if flips:
        return "Rank-sensitive to weight shifts: " + "; ".join(flips[:2]) + "."
    return (
        f"Top-2 ranking ({baseline_top2[0]}, {baseline_top2[1]}) is stable under "
        f"+/-{delta:.2f} single-factor weight perturbations."
    )


def score_priority_zones(
    building_exposures: list[dict[str, Any]],
    detections: list[dict[str, Any]],
    facilities_geojson: dict[str, Any],
    spatial_result: dict[str, Any],
    assumptions: dict[str, Any],
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Cluster exposed buildings and detections into ranked, scored priority zones.

    Args:
        building_exposures: Per-building exposure dicts from ``assess_building_exposure``.
        detections: Merged georeferenced UAV detections (flat dicts or GeoJSON Features).
        facilities_geojson: GeoJSON ``FeatureCollection`` of critical facilities.
        spatial_result: Output of ``SpatialReasonerAgent`` containing per-building
            isolation and nearest-node lookups under ``building_access``.
        assumptions: Occupancy and exposure-multiplier assumptions dict.
        cfg: Optional scoring configuration overriding ``configs/scoring.yaml``.

    Returns:
        List of ranked priority zone dicts ordered by descending ``total_score``,
        each containing ``zone_id`` (``Z-01``, ``Z-02``, ...), ``rank``,
        ``factor_values``, ``factor_contributions``, ``required_mobility``, and
        ``sensitivity_note``.
    """
    scoring_cfg = cfg if cfg is not None else load_yaml_config("scoring.yaml")
    cell_size_m = float(scoring_cfg["clustering"]["cell_size_m"])
    min_items = int(scoring_cfg["clustering"].get("min_exposed_items", 1))
    weights: dict[str, float] = {
        str(k): float(v) for k, v in scoring_cfg["weights"].items()
    }
    norm_cfg = scoring_cfg["normalisation"]
    max_people_ref = max(1.0, float(norm_cfg.get("max_exposed_people_ref", 120.0)))
    max_fac_ref = max(1.0, float(norm_cfg.get("max_critical_facilities_ref", 2.0)))
    delta = float(scoring_cfg.get("sensitivity", {}).get("perturbation_delta", 0.10))

    occ_per_floor = assumptions.get("occupancy_per_floor", {})
    exp_mult = assumptions.get("exposure_occupancy_multiplier", {})

    exposed_buildings = [
        b for b in building_exposures if str(b.get("inundation_exposure", "none")) != "none"
    ]
    parsed_dets: list[tuple[float, float, str, float]] = []
    for d in detections:
        parsed = _extract_detection_point(d)
        if parsed is not None:
            parsed_dets.append(parsed)

    if not exposed_buildings and not parsed_dets:
        return []

    all_lons = [float(b["centroid_lonlat"][0]) for b in exposed_buildings] + [
        p[0] for p in parsed_dets
    ]
    all_lats = [float(b["centroid_lonlat"][1]) for b in exposed_buildings] + [
        p[1] for p in parsed_dets
    ]
    ltp = LocalTangentPlane(sum(all_lats) / len(all_lats), sum(all_lons) / len(all_lons))

    access_by_bldg: dict[str, dict[str, Any]] = {
        str(a["building_id"]): a for a in spatial_result.get("building_access", [])
    }

    # Partition exposed items into deterministic metric grid cells of side cell_size_m.
    cells: dict[tuple[int, int], dict[str, Any]] = {}

    def _cell_key(lon: float, lat: float) -> tuple[int, int]:
        e_m, n_m = ltp.latlon_to_en(lat, lon)
        return (int(math.floor(e_m / cell_size_m)), int(math.floor(n_m / cell_size_m)))

    for b in exposed_buildings:
        lon, lat = float(b["centroid_lonlat"][0]), float(b["centroid_lonlat"][1])
        ck = _cell_key(lon, lat)
        bucket = cells.setdefault(
            ck, {"buildings": [], "detections": [], "facilities": [], "points_en": []}
        )
        bucket["buildings"].append(b)
        bucket["points_en"].append(ltp.latlon_to_en(lat, lon))

    for lon, lat, cls_name, conf in parsed_dets:
        ck = _cell_key(lon, lat)
        bucket = cells.setdefault(
            ck, {"buildings": [], "detections": [], "facilities": [], "points_en": []}
        )
        bucket["detections"].append(
            {"lon_deg": lon, "lat_deg": lat, "class": cls_name, "confidence": conf}
        )
        bucket["points_en"].append(ltp.latlon_to_en(lat, lon))

    # Attach critical facilities only to cells that already contain exposed items.
    for feat in facilities_geojson.get("features", []):
        props = feat.get("properties", {})
        ftype = str(props.get("facility_type", "")).lower()
        if ftype not in CRITICAL_FACILITY_TYPES:
            continue
        coords = feat.get("geometry", {}).get("coordinates", [])
        if len(coords) < 2:
            continue
        ck = _cell_key(float(coords[0]), float(coords[1]))
        if ck in cells:
            cells[ck]["facilities"].append(
                {
                    "id": str(props.get("id", "")),
                    "name": str(props.get("name", "")),
                    "facility_type": ftype,
                }
            )

    zones: list[dict[str, Any]] = []
    for ck in sorted(cells.keys()):
        bucket = cells[ck]
        n_items = len(bucket["buildings"]) + len(bucket["detections"])
        if n_items < min_items:
            continue

        mean_e = sum(p[0] for p in bucket["points_en"]) / len(bucket["points_en"])
        mean_n = sum(p[1] for p in bucket["points_en"]) / len(bucket["points_en"])
        c_lat, c_lon = ltp.en_to_latlon(mean_e, mean_n)

        # 1. Exposed people (explicit assumption-based estimate + direct person detections)
        est_people = 0.0
        sev_scores: list[float] = []
        isolated_count = 0
        inundated_count = 0
        node_votes: dict[str, int] = {}

        for b in bucket["buildings"]:
            bid = str(b["building_id"])
            btype = str(b.get("building_type", "residential"))
            floors = int(b.get("floors", 1))
            exp = str(b.get("inundation_exposure", "none"))
            est_people += (
                floors
                * float(occ_per_floor.get(btype, 6.0))
                * float(exp_mult.get(exp, 0.5))
            )
            sev_scores.append(SEVERITY_WEIGHTS.get(exp, 0.0))
            if exp == "inundated":
                inundated_count += 1
            acc = access_by_bldg.get(bid)
            if acc:
                if acc.get("isolated"):
                    isolated_count += 1
                nid = str(acc.get("nearest_node", ""))
                if nid:
                    node_votes[nid] = node_votes.get(nid, 0) + 1

        person_dets = sum(1 for d in bucket["detections"] if d["class"] == "person")
        est_people += float(person_dets)

        exposed_people_norm = min(1.0, est_people / max_people_ref)
        exposure_severity_norm = (
            sum(sev_scores) / len(sev_scores) if sev_scores else 0.5
        )
        fac_norm = min(1.0, len(bucket["facilities"]) / max_fac_ref)

        n_bldgs = len(bucket["buildings"])
        if n_bldgs > 0:
            isolated_frac = isolated_count / n_bldgs
            inundated_frac = inundated_count / n_bldgs
            # Even when an approach road remains technically open, heavy building
            # inundation degrades last-mile access; weight it at 0.65 vs. full cutoff.
            accessibility_cutoff_norm = min(
                1.0, max(isolated_frac, 0.65 * inundated_frac)
            )
        else:
            isolated_frac = 0.0
            inundated_frac = 0.0
            accessibility_cutoff_norm = 0.5

        if bucket["detections"]:
            det_conf_norm = min(
                1.0,
                sum(float(d["confidence"]) for d in bucket["detections"])
                / len(bucket["detections"]),
            )
        else:
            # Neutral 0.5 prior when a flood cluster has no UAV overflight detections.
            det_conf_norm = 0.5

        factor_values = {
            "exposed_people": round(exposed_people_norm, 6),
            "exposure_severity": round(exposure_severity_norm, 6),
            "critical_facilities": round(fac_norm, 6),
            "accessibility_cutoff": round(accessibility_cutoff_norm, 6),
            "detection_confidence": round(det_conf_norm, 6),
        }
        factor_contributions = {
            k: round(weights[k] * factor_values[k], 6) for k in weights
        }
        total_score = round(sum(factor_contributions.values()), 6)

        # Deterministic tie-break on (vote_count, node_id) picks the cluster's anchor node.
        nearest_node = (
            max(node_votes.items(), key=lambda kv: (kv[1], kv[0]))[0]
            if node_votes
            else ""
        )
        zone_isolated = (n_bldgs > 0 and isolated_count == n_bldgs) or (
            isolated_frac >= 0.5
        )
        zone_flooded_heavy = n_bldgs > 0 and inundated_frac >= 0.5
        if zone_isolated or zone_flooded_heavy:
            required_mobility = ["boat", "air"]
        else:
            required_mobility = ["road", "boat", "air"]

        zones.append(
            {
                "zone_id": f"Z-{ck[0]:+d}_{ck[1]:+d}",
                "grid_cell": [ck[0], ck[1]],
                "centroid_lonlat": [round(c_lon, 7), round(c_lat, 7)],
                "nearest_node": nearest_node,
                "building_ids": sorted(str(b["building_id"]) for b in bucket["buildings"]),
                "exposed_buildings_count": n_bldgs,
                "detections_count": len(bucket["detections"]),
                "critical_facilities": bucket["facilities"],
                "exposed_people_estimate": int(round(est_people)),
                "isolated": bool(zone_isolated),
                "required_mobility": required_mobility,
                "factor_values": factor_values,
                "factor_contributions": factor_contributions,
                "total_score": total_score,
            }
        )

    zones.sort(key=lambda z: (-float(z["total_score"]), z["zone_id"]))
    # Assign clean sequential zone IDs Z-01, Z-02, ... in rank order
    for idx, z in enumerate(zones, start=1):
        z["rank"] = idx
        z["zone_id"] = f"Z-{idx:02d}"

    sensitivity_note = _compute_sensitivity_note(zones, weights, delta)
    for z in zones:
        z["sensitivity_note"] = sensitivity_note

    return zones
