"""Building inundation exposure and road blocking assessment using Shapely STRtree.

Purpose:
    Intersect vectorised flood polygons with building footprints and road
    segments via an ``STRtree`` spatial index to classify building inundation
    exposure (``none | minor | major | inundated``) and flag blocked road
    segments.

Responsibilities:
    - Normalise heterogeneous flood polygon inputs (GeoJSON Features, raw
      geometries, or Shapely geometries) into valid Shapely polygons.
    - Accelerate building-vs-flood and road-vs-flood overlap queries with an
      R-tree (``STRtree``) and union overlapping flood polygons before area or
      length division so overlapping flood parts are never double-counted.
    - Orchestrate the full SAR-to-exposure pipeline for a mission directory.

Inputs/Outputs:
    - ``assess_building_exposure(buildings_geojson, flood_polygons, cfg=None)`` -> ``list[dict]``
    - ``assess_road_blocking(roads_geojson, flood_polygons, cfg=None)`` -> ``list[dict]``
    - ``run_flood_analysis(demo_dir: Path)`` -> ``dict[str, Any]``

Units & Conventions:
    - Flood overlap on buildings is explicitly named ``inundation_exposure``,
      never structural damage (remote sensing cannot inspect structural integrity).
    - Fraction thresholds are dimensionless ratios in ``[0.0, 1.0]`` loaded from
      ``configs/hazard.yaml``.
    - GeoJSON coordinates follow RFC 7946 ``[lon, lat]`` order.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.strtree import STRtree

from backend.app.core.config import load_yaml_config
from backend.app.hazard.flood import compute_flood_mask, mask_to_polygons
from backend.app.hazard.raster_io import load_sar_pair


def _to_shapely_polygons(flood_polygons: list[Any]) -> list[BaseGeometry]:
    """Convert GeoJSON Features, geometry dicts, or Shapely objects to valid geometries.

    Args:
        flood_polygons: Sequence of GeoJSON Feature dicts, geometry dicts, or
            Shapely ``BaseGeometry`` instances.

    Returns:
        List of valid, non-empty Shapely geometries ready for ``STRtree`` indexing.
    """
    geoms: list[BaseGeometry] = []
    for item in flood_polygons:
        if isinstance(item, BaseGeometry):
            geom = item
        elif isinstance(item, dict):
            geom = shape(item["geometry"]) if "geometry" in item else shape(item)
        else:
            continue
        if not geom.is_valid:
            geom = geom.buffer(0)
        if not geom.is_empty:
            geoms.append(geom)
    return geoms


def _classify_exposure(fraction: float, cutoffs: dict[str, float]) -> str:
    """Map a flooded-area fraction in ``[0, 1]`` to an inundation exposure tier.

    Args:
        fraction: Ratio of flooded footprint area to total footprint area.
        cutoffs: Threshold mapping with optional keys ``minor_min``,
            ``major_min``, and ``inundated_min``.

    Returns:
        One of ``"inundated"``, ``"major"``, ``"minor"``, or ``"none"``.
    """
    if fraction >= float(cutoffs.get("inundated_min", 0.65)):
        return "inundated"
    if fraction >= float(cutoffs.get("major_min", 0.30)):
        return "major"
    if fraction >= float(cutoffs.get("minor_min", 0.05)):
        return "minor"
    return "none"


def assess_building_exposure(
    buildings_geojson: dict[str, Any],
    flood_polygons: list[Any],
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Compute flooded-area fraction and ``inundation_exposure`` per building.

    Args:
        buildings_geojson: GeoJSON ``FeatureCollection`` of building polygons.
        flood_polygons: Flood polygon features or Shapely geometries.
        cfg: Optional hazard configuration dict (either full ``hazard.yaml`` or
            the ``building_severity_fraction`` sub-dict).

    Returns:
        List of per-building assessment dicts containing ``building_id``,
        ``flooded_area_fraction``, ``inundation_exposure``, ``centroid_lonlat``,
        and original building metadata/geometry.
    """
    if cfg is None:
        cutoffs = load_yaml_config("hazard.yaml")["building_severity_fraction"]
    elif "building_severity_fraction" in cfg:
        cutoffs = cfg["building_severity_fraction"]
    else:
        cutoffs = cfg

    flood_geoms = _to_shapely_polygons(flood_polygons)
    tree = STRtree(flood_geoms) if flood_geoms else None

    results: list[dict[str, Any]] = []
    for feat in buildings_geojson.get("features", []):
        props = dict(feat.get("properties", {}))
        b_geom = shape(feat["geometry"])
        if not b_geom.is_valid:
            b_geom = b_geom.buffer(0)
        b_area = float(b_geom.area)

        fraction = 0.0
        if tree is not None and b_area > 0.0:
            candidate_idxs = tree.query(b_geom)
            overlapping = [
                flood_geoms[int(i)]
                for i in candidate_idxs
                if flood_geoms[int(i)].intersects(b_geom)
            ]
            if overlapping:
                # Union overlapping flood polygons before measuring intersection
                # area so shared overlap between adjacent polygons is counted once.
                union_flood = unary_union(overlapping)
                inter_area = float(b_geom.intersection(union_flood).area)
                fraction = min(1.0, max(0.0, inter_area / b_area))

        exposure = _classify_exposure(fraction, cutoffs)
        centroid = b_geom.centroid
        results.append(
            {
                "building_id": str(props.get("id", "")),
                "building_type": str(props.get("building_type", "residential")),
                "floors": int(props.get("floors", 1)),
                "footprint_m2": float(props.get("footprint_m2", 0.0)),
                "flooded_area_fraction": round(fraction, 4),
                "inundation_exposure": exposure,
                "centroid_lonlat": [round(float(centroid.x), 7), round(float(centroid.y), 7)],
                "provenance": str(props.get("provenance", "simulated")),
                "geometry": feat["geometry"],
            }
        )
    return results


def assess_road_blocking(
    roads_geojson: dict[str, Any],
    flood_polygons: list[Any],
    cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Compute flooded-length fraction and blocked status per road segment.

    Args:
        roads_geojson: GeoJSON ``FeatureCollection`` of road ``LineString`` features.
        flood_polygons: Flood polygon features or Shapely geometries.
        cfg: Optional hazard configuration dict (either full ``hazard.yaml`` or
            the ``road_blocking`` sub-dict).

    Returns:
        List of per-road status dicts with ``road_id``, ``flooded_length_fraction``,
        ``blocked`` (bool), ``status`` (``"blocked"`` or ``"passable"``), and
        topology/geometry metadata.
    """
    if cfg is None:
        road_cfg = load_yaml_config("hazard.yaml")["road_blocking"]
    elif "road_blocking" in cfg:
        road_cfg = cfg["road_blocking"]
    else:
        road_cfg = cfg

    threshold = float(road_cfg.get("flooded_length_fraction_threshold", 0.15))
    flood_geoms = _to_shapely_polygons(flood_polygons)
    tree = STRtree(flood_geoms) if flood_geoms else None

    results: list[dict[str, Any]] = []
    for feat in roads_geojson.get("features", []):
        props = dict(feat.get("properties", {}))
        r_geom = shape(feat["geometry"])
        r_len = float(r_geom.length)

        fraction = 0.0
        if tree is not None and r_len > 0.0:
            candidate_idxs = tree.query(r_geom)
            overlapping = [
                flood_geoms[int(i)]
                for i in candidate_idxs
                if flood_geoms[int(i)].intersects(r_geom)
            ]
            if overlapping:
                # Union overlapping flood polygons so the intersected line length
                # never exceeds the road segment's own length.
                union_flood = unary_union(overlapping)
                inter_len = float(r_geom.intersection(union_flood).length)
                fraction = min(1.0, max(0.0, inter_len / r_len))

        blocked = bool(fraction >= threshold)
        results.append(
            {
                "road_id": str(props.get("id", "")),
                "u": str(props.get("u", "")),
                "v": str(props.get("v", "")),
                "name": str(props.get("name", "")),
                "road_class": str(props.get("road_class", "secondary")),
                "length_m": float(props.get("length_m", 0.0)),
                "speed_kmh": float(props.get("speed_kmh", 30.0)),
                "flooded_length_fraction": round(fraction, 4),
                "blocked": blocked,
                "status": "blocked" if blocked else "passable",
                "provenance": str(props.get("provenance", "simulated")),
                "geometry": feat["geometry"],
            }
        )
    return results


def run_flood_analysis(demo_dir: Path) -> dict[str, Any]:
    """Run the full SAR flood mask, building exposure, and road blocking pipeline.

    Args:
        demo_dir: Mission data directory containing ``satellite/``,
            ``buildings.geojson``, and ``roads.geojson``.

    Returns:
        Dictionary with keys ``provenance``, ``flood_polygons``,
        ``building_exposures``, ``road_statuses``, and aggregate ``summary``.
    """
    before_db, after_db, meta = load_sar_pair(demo_dir / "satellite")
    buildings_geojson = json.loads(
        (demo_dir / "buildings.geojson").read_text(encoding="utf-8")
    )
    roads_geojson = json.loads(
        (demo_dir / "roads.geojson").read_text(encoding="utf-8")
    )

    flood_mask = compute_flood_mask(before_db, after_db)
    flood_polygons = mask_to_polygons(flood_mask, meta)
    building_exposures = assess_building_exposure(buildings_geojson, flood_polygons)
    road_statuses = assess_road_blocking(roads_geojson, flood_polygons)

    exposure_counts: dict[str, int] = {"none": 0, "minor": 0, "major": 0, "inundated": 0}
    for b in building_exposures:
        level = b["inundation_exposure"]
        exposure_counts[level] = exposure_counts.get(level, 0) + 1

    blocked_roads = [r["road_id"] for r in road_statuses if r["blocked"]]
    total_flood_area_m2 = round(
        sum(float(f["properties"]["area_m2"]) for f in flood_polygons), 1
    )

    return {
        "provenance": str(meta.get("provenance", "simulated")),
        "flood_polygons": flood_polygons,
        "building_exposures": building_exposures,
        "road_statuses": road_statuses,
        "summary": {
            "flood_polygon_count": len(flood_polygons),
            "total_flood_area_m2": total_flood_area_m2,
            "flooded_pixel_count": int(flood_mask.sum()),
            "building_counts_by_inundation_exposure": exposure_counts,
            "exposed_buildings_total": sum(
                v for k, v in exposure_counts.items() if k != "none"
            ),
            "blocked_roads_count": len(blocked_roads),
            "total_roads_count": len(road_statuses),
            "blocked_road_ids": blocked_roads,
        },
    }
