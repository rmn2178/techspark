"""Response resource inventory and occupancy assumption loaders.

Purpose:
    Load and validate sample emergency response units (data/demo/resources.json)
    and editable occupancy assumptions (data/demo/assumptions.json) using
    StrictModel schemas.

Inputs/Outputs:
    - ResponseUnit(StrictModel)
    - load_resources(path: Path | None = None) -> dict[str, Any]
    - load_assumptions(path: Path | None = None) -> dict[str, Any]

Conventions & Units:
    - Speeds in km/h (speed_kmh), capacities in people (capacity_people).
    - Coordinates follow RFC 7946 [lon, lat].
    - Sample inventory and occupancy assumptions are always tagged with provenance.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from backend.app.core.compat import StrictModel, model_from_dict, model_to_dict
from backend.app.core.constants import DEMO_DATA_DIR

MobilityType = Literal["road", "boat", "air"]


class ResponseUnit(StrictModel):
    """Validated schema for a single emergency response unit."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    unit_type: str = Field(..., min_length=1)
    mobility: MobilityType
    capacity_people: int = Field(..., gt=0)
    speed_kmh: float = Field(..., gt=0.0)
    depot_id: str = Field(..., min_length=1)
    depot_node: str = Field(..., min_length=1)
    depot_lonlat: list[float] = Field(..., min_length=2, max_length=2)
    equipment: list[str] = Field(default_factory=list)


def load_resources(path: Path | None = None) -> dict[str, Any]:
    """Load and validate response units from resources.json."""
    target = path or (DEMO_DATA_DIR / "resources.json")
    raw: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
    validated_units = [
        model_to_dict(model_from_dict(ResponseUnit, unit))
        for unit in raw.get("units", [])
    ]
    return {
        "provenance": str(raw.get("provenance", "simulated")),
        "note": str(raw.get("note", "")),
        "units": validated_units,
    }


def load_assumptions(path: Path | None = None) -> dict[str, Any]:
    """Load editable occupancy and exposure multiplier assumptions from assumptions.json."""
    target = path or (DEMO_DATA_DIR / "assumptions.json")
    raw: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
    return {
        "provenance": str(raw.get("provenance", "simulated")),
        "editable": bool(raw.get("editable", True)),
        "note": str(raw.get("note", "")),
        "occupancy_per_floor": {
            str(k): float(v) for k, v in raw.get("occupancy_per_floor", {}).items()
        },
        "exposure_occupancy_multiplier": {
            str(k): float(v)
            for k, v in raw.get("exposure_occupancy_multiplier", {}).items()
        },
    }
