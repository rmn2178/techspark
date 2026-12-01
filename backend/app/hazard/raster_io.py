"""SAR raster I/O helpers with NPZ default and optional rasterio GeoTIFF support.

Purpose:
    Load before/after satellite backscatter rasters and their geospatial metadata
    from data/demo/satellite/ (before.npz, after.npz, metadata.json) without
    requiring rasterio at import time. Also supports synthetic numpy rasters
    directly for unit testing.

Inputs/Outputs:
    - load_sar_pair(satellite_dir: Path) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]
    - load_raster_array(path: Path) -> np.ndarray
    - make_synthetic_metadata(shape, bounds_lonlat, ...) -> dict[str, Any]

Conventions & Units:
    - SAR backscatter values in decibels (_db, float32).
    - Row 0 corresponds to the northern edge of bounds_lonlat ([west, south, east, north]).
    - Datum WGS84 (EPSG:4326), RFC 7946 [lon, lat] ordering.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np


def load_raster_array(path: Path) -> np.ndarray:
    """Load a 2D float32 raster array from .npz, .npy, or (if rasterio is installed) GeoTIFF."""
    suffix = path.suffix.lower()
    if suffix == ".npz":
        with np.load(path) as data:
            if "vv_db" in data:
                return np.asarray(data["vv_db"], dtype=np.float32)
            first_key = list(data.keys())[0]
            return np.asarray(data[first_key], dtype=np.float32)
    if suffix == ".npy":
        return np.asarray(np.load(path), dtype=np.float32)
    if suffix in {".tif", ".tiff"}:
        try:
            import rasterio  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "rasterio is not installed; use .npz/.npy rasters or install rasterio"
            ) from exc
        with rasterio.open(path) as src:
            return np.asarray(src.read(1), dtype=np.float32)
    raise ValueError(f"Unsupported raster format: {path.suffix}")


def load_sar_pair(satellite_dir: Path) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Load before/after SAR backscatter rasters and metadata.json from satellite_dir."""
    meta_path = satellite_dir / "metadata.json"
    meta: dict[str, Any] = json.loads(meta_path.read_text(encoding="utf-8"))

    before_path = satellite_dir / "before.npz"
    after_path = satellite_dir / "after.npz"
    if not before_path.exists():
        before_path = satellite_dir / "before.tif"
    if not after_path.exists():
        after_path = satellite_dir / "after.tif"

    before_db = load_raster_array(before_path)
    after_db = load_raster_array(after_path)
    return before_db, after_db, meta


def make_synthetic_metadata(
    shape: tuple[int, int],
    bounds_lonlat: list[float],
    pixel_size_m: float = 5.0,
    provenance: str = "simulated",
) -> dict[str, Any]:
    """Construct a minimal satellite metadata dictionary for synthetic test rasters."""
    height_px, width_px = int(shape[0]), int(shape[1])
    west, south, east, north = [float(v) for v in bounds_lonlat]
    return {
        "provenance": provenance,
        "sensor": "Synthetic SAR Test Raster",
        "crs": "EPSG:4326",
        "units": "dB",
        "width_px": width_px,
        "height_px": height_px,
        "pixel_size_m": float(pixel_size_m),
        "bounds_lonlat": [west, south, east, north],
        "origin_lat_deg": (south + north) / 2.0,
        "origin_lon_deg": (west + east) / 2.0,
    }
