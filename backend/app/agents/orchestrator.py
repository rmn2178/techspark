"""MissionOrchestrator coordinating all six Floodline agents and content-hashed caching.

Inputs/Outputs:
- MissionOrchestrator.run_mission(...) -> MissionRunBundle (MissionState + GeoJSON, CSV, VTT, MP4)
Conventions: Stateless by construction — run_id is a deterministic SHA-256 content hash of inputs
and config; cache misses recompute deterministically.
"""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.app.agents.damage_analyst import DamageAnalystAgent
from backend.app.agents.image_interpreter import ImageInterpreterAgent
from backend.app.agents.llm import GeminiLLMClient, LLMClientProtocol, NoKeyLLMClient
from backend.app.agents.prioritiser import PrioritiserAgent
from backend.app.agents.response_planner import ResponsePlannerAgent
from backend.app.agents.spatial_reasoner import SpatialReasonerAgent
from backend.app.agents.state import MissionState
from backend.app.agents.verifier import VerifierAgent
from backend.app.core.cache import BoundedCache, compute_content_hash
from backend.app.core.config import Settings, get_settings
from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.export.csv_export import detections_to_csv
from backend.app.export.geojson import detections_to_geojson
from backend.app.perception.annotate import annotate_frame, encode_annotated_video
from backend.app.perception.captions import generate_webvtt
from backend.app.perception.detectors.base import DetectorProtocol
from backend.app.perception.video_io import iter_video_frames, load_telemetry_csv


@dataclass
class MissionRunBundle:
    """Complete cached outputs for a mission run identified by content-hash run_id."""

    run_id: str
    state: MissionState
    detections_geojson: dict[str, Any]
    detections_csv: str
    captions_vtt: str
    annotated_video_path: Path | None
    layers_geojson: dict[str, Any]


class MissionOrchestrator:
    """Executes the 6-agent pipeline sequentially and caches bundles by content-hash run_id."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        demo_dir: Path | None = None,
        detector: DetectorProtocol | None = None,
        llm_client: LLMClientProtocol | None = None,
        artifacts_dir: Path | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._demo_dir = demo_dir or self._settings.demo_data_dir or DEMO_DATA_DIR
        self._detector = detector
        self._llm = llm_client or self._build_llm_client()
        self._artifacts_dir = artifacts_dir or Path(tempfile.gettempdir()) / "floodline_runs"
        self._cache: BoundedCache[MissionRunBundle] = BoundedCache(max_items=8)

    def _build_llm_client(self) -> LLMClientProtocol:
        if self._settings.has_gemini_key:
            return GeminiLLMClient(
                api_key=self._settings.gemini_api_key,
                model=self._settings.gemini_model,
                timeout_s=self._settings.gemini_timeout_s,
            )
        return NoKeyLLMClient()

    def compute_run_id(
        self,
        *,
        detector_backend: str | None = None,
        frame_stride: int | None = None,
        edge_profile: str | None = None,
    ) -> str:
        """Compute deterministic content-hash run_id from mission inputs and configuration."""
        sat_meta_path = self._demo_dir / "satellite" / "metadata.json"
        sat_meta = (
            json.loads(sat_meta_path.read_text(encoding="utf-8"))
            if sat_meta_path.is_file()
            else {}
        )
        payload = {
            "demo_dir": str(self._demo_dir.name),
            "before": sat_meta.get("before_timestamp_utc", ""),
            "after": sat_meta.get("after_timestamp_utc", ""),
            "detector_backend": detector_backend or self._settings.detector_backend,
            "frame_stride": int(frame_stride or self._settings.frame_stride),
            "edge_profile": edge_profile or self._settings.edge_profile,
            "llm_mode": self._llm.mode,
        }
        return compute_content_hash(payload, length=16)

    def get_cached(self, run_id: str) -> MissionRunBundle | None:
        return self._cache.get(run_id)

    def run_mission(
        self,
        *,
        detector_backend: str | None = None,
        frame_stride: int | None = None,
        edge_profile: str | None = None,
        render_video: bool = True,
        force_recompute: bool = False,
    ) -> MissionRunBundle:
        """Run all 6 specialized agents and build export artifacts, caching by run_id."""
        backend_name = detector_backend or self._settings.detector_backend
        stride = int(frame_stride or self._settings.frame_stride)
        profile = edge_profile or self._settings.edge_profile
        run_id = self.compute_run_id(
            detector_backend=backend_name,
            frame_stride=stride,
            edge_profile=profile,
        )

        if not force_recompute:
            cached = self._cache.get(run_id)
            if cached is not None:
                return cached

        sat_meta_path = self._demo_dir / "satellite" / "metadata.json"
        sat_meta = json.loads(sat_meta_path.read_text(encoding="utf-8"))
        aoi_data = json.loads((self._demo_dir / "aoi.geojson").read_text(encoding="utf-8"))
        mission_name = str(
            aoi_data.get("properties", {}).get("scenario", "Adyar Sector Flood (Simulated)")
        )
        provenance = "real" if sat_meta.get("provenance") == "real" else "simulated"

        state = MissionState(
            run_id=run_id,
            mission_name=mission_name,
            provenance=provenance,
            detector_backend=backend_name,
            edge_profile=profile,
            frame_stride=stride,
            llm_mode=self._llm.mode,
            before_timestamp_utc=str(sat_meta.get("before_timestamp_utc", "")),
            after_timestamp_utc=str(sat_meta.get("after_timestamp_utc", "")),
        )

        img_agent = ImageInterpreterAgent(
            demo_dir=self._demo_dir,
            detector=self._detector,
            llm_client=self._llm,
        )
        agents = [
            img_agent,
            DamageAnalystAgent(demo_dir=self._demo_dir),
            SpatialReasonerAgent(demo_dir=self._demo_dir),
            PrioritiserAgent(demo_dir=self._demo_dir),
            ResponsePlannerAgent(demo_dir=self._demo_dir, llm_client=self._llm),
            VerifierAgent(llm_client=self._llm),
        ]
        for agent in agents:
            state = agent.run(state)

        detections_geojson = detections_to_geojson(
            state.detections,
            run_id=run_id,
            provenance=state.provenance,
            backend=state.detector_backend,
        )
        detections_csv = detections_to_csv(state.detections)
        captions_vtt = generate_webvtt(state.detections)

        video_path: Path | None = None
        if render_video and img_agent.last_edge_result is not None:
            video_path = self._render_annotated_video(
                run_id=run_id,
                tracked_by_frame=img_agent.last_edge_result.tracked_by_frame,
                frame_stride=stride,
                backend=state.detector_backend,
                provenance=state.provenance,
            )

        layers_geojson = self._build_layers_payload(state)
        bundle = MissionRunBundle(
            run_id=run_id,
            state=state,
            detections_geojson=detections_geojson,
            detections_csv=detections_csv,
            captions_vtt=captions_vtt,
            annotated_video_path=video_path,
            layers_geojson=layers_geojson,
        )
        self._cache.set(run_id, bundle)
        return bundle

    def _render_annotated_video(
        self,
        *,
        run_id: str,
        tracked_by_frame: dict[int, list[Any]],
        frame_stride: int,
        backend: str,
        provenance: str,
    ) -> Path:
        uav_dir = self._demo_dir / "uav"
        telemetry = load_telemetry_csv(uav_dir / "telemetry.csv")
        annotated_frames = []
        for frame_idx, _t_s, frame_bgr in iter_video_frames(
            uav_dir / "mission_clip.mp4", frame_stride=frame_stride
        ):
            annotated_frames.append(
                annotate_frame(
                    frame_bgr,
                    tracked_by_frame.get(frame_idx, []),
                    telemetry.get(frame_idx),
                    backend_label=backend,
                    provenance_label=provenance.upper(),
                )
            )
        out_path = self._artifacts_dir / run_id / "annotated.mp4"
        return encode_annotated_video(annotated_frames, out_path, fps=5.0 / max(1, frame_stride))

    def _build_layers_payload(self, state: MissionState) -> dict[str, Any]:
        """Build combined map layers payload (AOI, flood polygons, buildings, roads, facilities)."""
        aoi = json.loads((self._demo_dir / "aoi.geojson").read_text(encoding="utf-8"))
        buildings = json.loads((self._demo_dir / "buildings.geojson").read_text(encoding="utf-8"))
        roads = json.loads((self._demo_dir / "roads.geojson").read_text(encoding="utf-8"))
        facilities = json.loads((self._demo_dir / "facilities.geojson").read_text(encoding="utf-8"))

        exp_by_id = {str(b["building_id"]): b for b in state.building_exposures}
        cutoff_set = set(state.cutoff_building_ids)
        for feat in buildings.get("features", []):
            bid = str(feat.get("properties", {}).get("id", ""))
            exp = exp_by_id.get(bid, {})
            feat["properties"]["inundation_exposure"] = exp.get("inundation_exposure", "none")
            feat["properties"]["flooded_fraction"] = exp.get("flooded_fraction", 0.0)
            feat["properties"]["isolated"] = bid in cutoff_set

        road_by_id = {str(r["road_id"]): r for r in state.road_statuses}
        for feat in roads.get("features", []):
            rid = str(feat.get("properties", {}).get("id", ""))
            rs = road_by_id.get(rid, {})
            feat["properties"]["blocked"] = bool(rs.get("blocked", False))
            feat["properties"]["flooded_fraction"] = rs.get("flooded_fraction", 0.0)

        return {
            "run_id": state.run_id,
            "provenance": state.provenance,
            "aoi": aoi,
            "flood_polygons": state.flood_polygons_geojson,
            "buildings": buildings,
            "roads": roads,
            "facilities": facilities,
        }
