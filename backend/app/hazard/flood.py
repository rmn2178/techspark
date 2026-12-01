"""SAR flood-extent mask computation and vectorisation to GeoJSON polygons.

Purpose:
    Detect newly inundated flood areas from before/after SAR VV backscatter
    rasters (in dB) using speckle filtering, water thresholding (fixed dB or
    Otsu), and before/after change detection, then vectorise the binary mask
    into RFC 7946 GeoJSON polygons ([lon, lat]).

Inputs/Outputs:
    - compute_flood_mask(before_db, after_db, cfg=None) -> np.ndarray (bool)
    - mask_to_polygons(mask, meta) -> list[dict[str, Any]] (GeoJSON Features)

Conventions & Units:
    - Backscatter in decibels (_db); lower backscatter indicates specular water.
    - Output GeoJSON coordinates strictly follow RFC 7946 [lon, lat] order.
    - Polygon areas computed in square metres (_m2) using LocalTangentPlane.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np
from shapely.geometry import Polygon, mapping

from backend.app.core.config import load_yaml_config
from backend.app.geo.crs import LocalTangentPlane


def _speckle_filter(arr_db: np.ndarray, kernel_px: int) -> np.ndarray:
    """Apply median speckle filter (or box filter fallback for large kernels) to float32 SAR."""
    arr_f32 = np.asarray(arr_db, dtype=np.float32)
    k = int(kernel_px)
    if k <= 1:
        return arr_f32
    if k % 2 == 0:
        k += 1
    if k in (3, 5):
        return cv2.medianBlur(arr_f32, k)
    return cv2.blur(arr_f32, (k, k))


def _otsu_threshold_db(arr_db: np.ndarray) -> float:
    """Compute Otsu water threshold in dB by quantising backscatter to uint8."""
    vmin = float(np.nanmin(arr_db))
    vmax = float(np.nanmax(arr_db))
    if vmax - vmin < 1e-3:
        return vmin - 1.0
    scaled = np.clip((arr_db - vmin) / (vmax - vmin) * 255.0, 0.0, 255.0).astype(np.uint8)
    thresh_u8, _ = cv2.threshold(scaled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return vmin + (float(thresh_u8) / 255.0) * (vmax - vmin)


def compute_flood_mask(
    before_db: np.ndarray,
    after_db: np.ndarray,
    cfg: dict[str, Any] | None = None,
) -> np.ndarray:
    """Compute a binary flood mask (bool) from before/after SAR VV dB arrays."""
    if before_db.shape != after_db.shape:
        raise ValueError(
            f"before_db shape {before_db.shape} != after_db shape {after_db.shape}"
        )

    sar_cfg: dict[str, Any]
    if cfg is None:
        sar_cfg = load_yaml_config("hazard.yaml")["sar"]
    elif "sar" in cfg:
        sar_cfg = cfg["sar"]
    else:
        sar_cfg = cfg

    kernel_px = int(sar_cfg.get("speckle_kernel_px", 3))
    water_thresh_db = float(sar_cfg.get("water_threshold_db", -15.0))
    change_thresh_db = float(sar_cfg.get("change_threshold_db", -3.0))
    use_otsu = bool(sar_cfg.get("use_otsu", False))

    before_filt = _speckle_filter(before_db, kernel_px)
    after_filt = _speckle_filter(after_db, kernel_px)

    if use_otsu:
        water_thresh_db = _otsu_threshold_db(after_filt)

    after_water = after_filt <= water_thresh_db
    before_water = before_filt <= water_thresh_db
    diff_db = after_filt - before_filt

    # Newly inundated pixels: water in 'after', not permanent water in 'before', and backscatter dropped
    flood_mask = after_water & (~before_water) & (diff_db <= change_thresh_db)
    return np.asarray(flood_mask, dtype=bool)


def mask_to_polygons(
    mask: np.ndarray,
    meta: dict[str, Any],
    min_area_m2: float = 25.0,
) -> list[dict[str, Any]]:
    """Vectorise a 2D binary flood mask into RFC 7946 GeoJSON Polygon features."""
    mask_u8 = (np.asarray(mask, dtype=bool)).astype(np.uint8)
    if not np.any(mask_u8):
        return []

    height_px, width_px = mask_u8.shape
    west, south, east, north = [float(v) for v in meta["bounds_lonlat"]]
    origin_lat = float(meta.get("origin_lat_deg", (south + north) / 2.0))
    origin_lon = float(meta.get("origin_lon_deg", (west + east) / 2.0))
    provenance = str(meta.get("provenance", "simulated"))
    ltp = LocalTangentPlane(origin_lat, origin_lon)

    contours, _ = cv2.findContours(mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    features: list[dict[str, Any]] = []

    for idx, contour in enumerate(contours):
        pts = contour.reshape(-1, 2)
        if pts.shape[0] < 3:
            continue

        lonlat_ring: list[tuple[float, float]] = []
        metric_ring: list[tuple[float, float]] = []
        for col, row in pts:
            lon = west + ((float(col) + 0.5) / float(width_px)) * (east - west)
            lat = north - ((float(row) + 0.5) / float(height_px)) * (north - south)
            lonlat_ring.append((round(lon, 7), round(lat, 7)))
            e_m, n_m = ltp.latlon_to_en(lat, lon)
            metric_ring.append((e_m, n_m))

        poly_lonlat = Polygon(lonlat_ring)
        if not poly_lonlat.is_valid:
            poly_lonlat = poly_lonlat.buffer(0)
        if poly_lonlat.is_empty:
            continue

        poly_metric = Polygon(metric_ring)
        if not poly_metric.is_valid:
            poly_metric = poly_metric.buffer(0)
        area_m2 = float(poly_metric.area)
        if area_m2 < min_area_m2:
            continue

        geom = mapping(poly_lonlat)
        if geom["type"] not in ("Polygon", "MultiPolygon"):
            continue

        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": f"FLOOD-{len(features) + 1:03d}",
                    "area_m2": round(area_m2, 1),
                    "hazard_type": "flood_inundation",
                    "provenance": provenance,
                },
                "geometry": geom,
            }
        )
        _ = idx

    return features
