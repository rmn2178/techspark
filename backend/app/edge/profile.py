"""Edge execution profile loader reading configs/edge_profiles.yaml.

Inputs/Outputs: EdgeProfile Pydantic model for cpu vs jetson (explicitly marked tested_on_device).
Conventions: Jetson profile is documented as untested on physical hardware.
"""

from __future__ import annotations

from pydantic import Field

from backend.app.core.compat import StrictModel
from backend.app.core.config import load_yaml_config


class EdgeProfile(StrictModel):
    """Execution profile specifying runtime providers, stride, resolution cap, and precision."""

    name: str
    description: str
    providers: list[str]
    frame_stride: int = Field(..., ge=1)
    max_width_px: int = Field(..., ge=160)
    precision: str
    tested_on_device: bool


def load_edge_profile(profile_name: str = "cpu") -> EdgeProfile:
    """Load a named edge profile from configs/edge_profiles.yaml."""
    raw = load_yaml_config("edge_profiles.yaml")
    profiles = raw.get("profiles", {})
    if profile_name not in profiles:
        available = ", ".join(sorted(profiles.keys()))
        raise ValueError(f"Unknown edge profile '{profile_name}'. Available: {available}")
    entry = dict(profiles[profile_name])
    entry["name"] = profile_name
    return EdgeProfile(**entry)


def list_edge_profiles() -> dict[str, EdgeProfile]:
    """Return all configured edge execution profiles."""
    raw = load_yaml_config("edge_profiles.yaml")
    profiles = raw.get("profiles", {})
    return {name: EdgeProfile(name=name, **cfg) for name, cfg in profiles.items()}
