"""Digital Elevation Model (DEM) protocol and default flat-ground implementation.

Purpose:
    Provide an extensible terrain-elevation hook for ray-ground intersection so
    flat-ground projection (default) can be swapped for a real DEM without
    changing georeferencing callers.

Inputs/Outputs:
    - ElevationModel protocol: get_elevation_m(lat_deg, lon_deg) -> float
    - FlatGroundElevation(ground_elevation_m=0.0): constant elevation in metres MSL.

Conventions & Units:
    - Coordinates in WGS84 degrees (_deg).
    - Elevations in metres above mean sea level (_m).
"""

from __future__ import annotations

from typing import Protocol


class ElevationModel(Protocol):
    """Protocol for querying terrain elevation in metres MSL at a WGS84 location."""

    def get_elevation_m(self, lat_deg: float, lon_deg: float) -> float:
        """Return ground elevation in metres MSL at (lat_deg, lon_deg)."""
        ...


class FlatGroundElevation:
    """Default flat-ground elevation model returning a constant ground elevation in metres."""

    def __init__(self, ground_elevation_m: float = 0.0) -> None:
        self.ground_elevation_m: float = float(ground_elevation_m)

    def get_elevation_m(self, lat_deg: float, lon_deg: float) -> float:
        """Return constant ground elevation in metres MSL."""
        _ = (lat_deg, lon_deg)
        return self.ground_elevation_m
