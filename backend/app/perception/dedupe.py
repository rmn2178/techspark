"""Spatial deduplication of multi-frame georeferenced detections in metric coordinates.

Inputs/Outputs:
- deduplicate_georef_detections(detections, radius_by_class_m) -> list[GeorefDetection]
Conventions: Distances computed in metres via backend.app.geo.crs.LocalTangentPlane, never degrees.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from backend.app.geo.crs import distance_m
from backend.app.perception.types import GeorefDetection


def deduplicate_georef_detections(
    detections: Sequence[GeorefDetection],
    radius_by_class_m: Mapping[str, float] | None = None,
) -> list[GeorefDetection]:
    """Merge same-class georeferenced detections within a configured metre radius.

    Ensures an object observed across many consecutive UAV frames is counted once,
    retaining the highest-confidence observation's metadata while averaging the
    georeferenced centroid across merged observations.
    """
    if not detections:
        return []

    radii = dict(radius_by_class_m or {})
    default_radius = float(radii.get("default", 8.0))

    ordered = sorted(
        detections,
        key=lambda d: (-d.confidence, d.frame_index, d.track_id, d.id),
    )

    clusters: list[list[GeorefDetection]] = []
    cluster_centroids: list[tuple[float, float]] = []

    for det in ordered:
        radius_m = float(radii.get(det.class_name, default_radius))
        best_idx: int | None = None
        best_dist = float("inf")

        for idx, cluster in enumerate(clusters):
            if cluster[0].class_name != det.class_name:
                continue
            c_lat, c_lon = cluster_centroids[idx]
            dist = distance_m(c_lat, c_lon, det.lat_deg, det.lon_deg)
            if dist <= radius_m and dist < best_dist:
                best_dist = dist
                best_idx = idx

        if best_idx is None:
            clusters.append([det])
            cluster_centroids.append((det.lat_deg, det.lon_deg))
        else:
            clusters[best_idx].append(det)
            members = clusters[best_idx]
            mean_lat = sum(m.lat_deg for m in members) / len(members)
            mean_lon = sum(m.lon_deg for m in members) / len(members)
            cluster_centroids[best_idx] = (mean_lat, mean_lon)

    merged: list[GeorefDetection] = []
    for idx, members in enumerate(clusters):
        rep = members[0]
        mean_lat, mean_lon = cluster_centroids[idx]
        merged.append(
            GeorefDetection(
                id=f"DET-{idx + 1:03d}",
                class_name=rep.class_name,
                confidence=round(max(m.confidence for m in members), 4),
                bbox_px=rep.bbox_px,
                frame_index=rep.frame_index,
                video_time_s=rep.video_time_s,
                timestamp_utc=rep.timestamp_utc,
                source=rep.source,
                track_id=rep.track_id,
                lat_deg=round(mean_lat, 7),
                lon_deg=round(mean_lon, 7),
                georef=rep.georef,
                severity=rep.severity,
                basis=rep.basis,
                zone_id=rep.zone_id,
                provenance=rep.provenance,
                backend=rep.backend,
                observation_count=len(members),
            )
        )

    merged.sort(key=lambda d: (d.frame_index, d.class_name, d.id))
    return merged
