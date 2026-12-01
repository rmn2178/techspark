"""Metric local tangent plane (Azimuthal Equidistant) CRS utilities.

Purpose:
    Convert between WGS84 geographic coordinates (latitude/longitude in degrees)
    and a local metric East-North tangent plane (metres) centred on an arbitrary
    origin, and compute metric horizontal distances without using degree approximations.

Inputs/Outputs:
    - LocalTangentPlane(origin_lat_deg, origin_lon_deg)
    - latlon_to_en(lat_deg, lon_deg) -> (east_m, north_m)
    - en_to_latlon(east_m, north_m) -> (lat_deg, lon_deg)
    - distance_m(lat1_deg, lon1_deg, lat2_deg, lon2_deg) -> float (metres)

Conventions & Units:
    - Datum: WGS84 (EPSG:4326).
    - Geographic arguments in this module are explicitly ordered (lat_deg, lon_deg).
    - Local planar coordinates are (east_m, north_m) in metres (+X East, +Y North).
    - All distances and errors are reported in metres (_m), never degrees.
"""

from __future__ import annotations

import math

import numpy as np
from pyproj import CRS, Transformer

WGS84_CRS = CRS.from_epsg(4326)


class LocalTangentPlane:
    """Metric Azimuthal Equidistant local tangent plane centred on (origin_lat_deg, origin_lon_deg)."""

    def __init__(self, origin_lat_deg: float, origin_lon_deg: float) -> None:
        if not (-90.0 <= origin_lat_deg <= 90.0):
            raise ValueError(f"origin_lat_deg out of range [-90, 90]: {origin_lat_deg}")
        if not (-180.0 <= origin_lon_deg <= 180.0):
            raise ValueError(f"origin_lon_deg out of range [-180, 180]: {origin_lon_deg}")

        self.origin_lat_deg: float = float(origin_lat_deg)
        self.origin_lon_deg: float = float(origin_lon_deg)

        proj_str = (
            f"+proj=aeqd +lat_0={self.origin_lat_deg:.12f} "
            f"+lon_0={self.origin_lon_deg:.12f} +datum=WGS84 +units=m +no_defs"
        )
        self._local_crs = CRS.from_proj4(proj_str)
        # always_xy=True enforces (lon, lat) <-> (east, north) inside pyproj
        self._fwd = Transformer.from_crs(WGS84_CRS, self._local_crs, always_xy=True)
        self._inv = Transformer.from_crs(self._local_crs, WGS84_CRS, always_xy=True)

    def latlon_to_en(self, lat_deg: float, lon_deg: float) -> tuple[float, float]:
        """Project WGS84 (lat_deg, lon_deg) to local (east_m, north_m) in metres."""
        east_m, north_m = self._fwd.transform(float(lon_deg), float(lat_deg))
        return float(east_m), float(north_m)

    def en_to_latlon(self, east_m: float, north_m: float) -> tuple[float, float]:
        """Unproject local (east_m, north_m) in metres to WGS84 (lat_deg, lon_deg)."""
        lon_deg, lat_deg = self._inv.transform(float(east_m), float(north_m))
        return float(lat_deg), float(lon_deg)

    def en_to_latlon_batch(
        self, east_m: np.ndarray, north_m: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Vectorised unprojection of (east_m, north_m) arrays to (lat_deg, lon_deg) arrays."""
        e_arr = np.asarray(east_m, dtype=np.float64).ravel()
        n_arr = np.asarray(north_m, dtype=np.float64).ravel()
        if e_arr.size == 1:
            lon_val, lat_val = self._inv.transform(float(e_arr[0]), float(n_arr[0]))
            return np.array([float(lat_val)], dtype=np.float64), np.array(
                [float(lon_val)], dtype=np.float64
            )
        lon_arr, lat_arr = self._inv.transform(e_arr, n_arr)
        return np.asarray(lat_arr, dtype=np.float64), np.asarray(lon_arr, dtype=np.float64)

    def distance_m(
        self, lat1_deg: float, lon1_deg: float, lat2_deg: float, lon2_deg: float
    ) -> float:
        """Compute metric planar distance (metres) between two WGS84 points on this tangent plane."""
        e1, n1 = self.latlon_to_en(lat1_deg, lon1_deg)
        e2, n2 = self.latlon_to_en(lat2_deg, lon2_deg)
        return float(math.hypot(e2 - e1, n2 - n1))


def distance_m(
    lat1_deg: float, lon1_deg: float, lat2_deg: float, lon2_deg: float
) -> float:
    """Compute metric distance in metres between two WGS84 coordinates using a centred AEQD plane."""
    ltp = LocalTangentPlane(lat1_deg, lon1_deg)
    e2, n2 = ltp.latlon_to_en(lat2_deg, lon2_deg)
    return float(math.hypot(e2, n2))
