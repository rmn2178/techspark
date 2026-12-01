"""Typed shared MissionState passed across all six Floodline agents.

Inputs/Outputs: Single Pydantic StrictModel holding stage outputs and immutable agent trace.
Conventions: Provenance and rationale_source (gemini|template) are explicitly tracked.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from backend.app.agents.base import AgentTraceEntry
from backend.app.core.compat import StrictModel
from backend.app.perception.types import GeorefDetection


class VerifierCheck(StrictModel):
    """Result of a single deterministic invariant check performed by VerifierAgent."""

    name: str
    passed: bool
    detail: str


class VerifierReport(StrictModel):
    """Aggregate deterministic verification report attached to MissionState."""

    passed: bool
    checks: list[VerifierCheck] = Field(default_factory=list)
    retries_used: int = 0
    rationale_source: Literal["gemini", "template"] = "template"


class MissionState(StrictModel):
    """Typed shared state mutated sequentially by the 6-agent orchestrator."""

    run_id: str
    mission_name: str = "Adyar Sector Flood (Simulated)"
    provenance: Literal["real", "simulated"] = "simulated"
    detector_backend: str = "reference"
    edge_profile: str = "cpu"
    frame_stride: int = 2
    llm_mode: str = "template"
    before_timestamp_utc: str = ""
    after_timestamp_utc: str = ""

    # Stage 1: Image Interpreter
    frames_processed: int = 0
    raw_detection_count: int = 0
    detections: list[GeorefDetection] = Field(default_factory=list)
    visual_summary: str = ""
    visual_summary_source: Literal["gemini", "template"] = "template"

    # Stage 2: Damage Analyst
    flood_polygons_geojson: dict[str, Any] = Field(default_factory=dict)
    flood_area_m2: float = 0.0
    building_exposures: list[dict[str, Any]] = Field(default_factory=list)
    road_statuses: list[dict[str, Any]] = Field(default_factory=list)
    blocked_road_ids: list[str] = Field(default_factory=list)

    # Stage 3: Spatial Reasoner
    facilities: list[dict[str, Any]] = Field(default_factory=list)
    access_summary: dict[str, Any] = Field(default_factory=dict)
    cutoff_building_ids: list[str] = Field(default_factory=list)

    # Stage 4: Prioritiser
    zones: list[dict[str, Any]] = Field(default_factory=list)
    assumptions: dict[str, Any] = Field(default_factory=dict)

    # Stage 5: Response Planner
    resources: list[dict[str, Any]] = Field(default_factory=list)
    assignments: list[dict[str, Any]] = Field(default_factory=list)
    rationale_source: Literal["gemini", "template"] = "template"
    facts_payload: dict[str, Any] = Field(default_factory=dict)

    # Stage 6: Verifier
    verifier_report: VerifierReport | None = None

    # Immutable append-only audit trace
    trace: list[AgentTraceEntry] = Field(default_factory=list)
