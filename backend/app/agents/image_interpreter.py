"""Image Interpreter agent: UAV perception, tracking, georeferencing, and deduplication.

Inputs/Outputs: Runs EdgePipeline + spatial deduplication on UAV frames, populates
MissionState.detections, and produces a grounded visual summary (Gemini or labelled template).
Conventions: Untrusted metadata is delimited with <untrusted_data> tags.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from backend.app.agents.base import BaseAgent
from backend.app.agents.llm import LLMClientProtocol, NoKeyLLMClient, wrap_untrusted_data
from backend.app.agents.state import MissionState
from backend.app.core.config import load_yaml_config
from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.edge.pipeline import EdgePipeline, EdgeRunResult
from backend.app.edge.profile import load_edge_profile
from backend.app.perception.dedupe import deduplicate_georef_detections
from backend.app.perception.detectors.base import DetectorProtocol

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "image_interpreter.md"


class ImageInterpreterAgent(BaseAgent):
    """Specialized agent performing UAV object detection, georeferencing, and deduplication."""

    agent_name = "image_interpreter"
    role = "UAV perception, tracking, georeferencing, and visual summary"

    def __init__(
        self,
        *,
        demo_dir: Path = DEMO_DATA_DIR,
        detector: DetectorProtocol | None = None,
        llm_client: LLMClientProtocol | None = None,
    ) -> None:
        self._demo_dir = demo_dir
        self._detector = detector
        self._llm: LLMClientProtocol = llm_client or NoKeyLLMClient()
        self.last_edge_result: EdgeRunResult | None = None

    def _execute(self, state: MissionState) -> dict[str, Any]:
        det_cfg = load_yaml_config("detector.yaml")
        profile = load_edge_profile(state.edge_profile)
        pipeline = EdgePipeline(detector=self._detector, profile=profile)

        uav_dir = self._demo_dir / "uav"
        edge_res = pipeline.run(
            video_path=uav_dir / "mission_clip.mp4",
            telemetry_path=uav_dir / "telemetry.csv",
            camera_path=uav_dir / "camera.json",
            frame_stride=state.frame_stride,
        )
        self.last_edge_result = edge_res

        radius_cfg = det_cfg.get("spatial_dedupe", {}).get("radius_m", {})
        merged = deduplicate_georef_detections(
            edge_res.georef_detections, radius_by_class_m=radius_cfg
        )

        state.frames_processed = edge_res.frames_processed
        state.raw_detection_count = edge_res.raw_detection_count
        state.detector_backend = edge_res.backend
        state.detections = merged

        counts = Counter(d.class_name for d in merged)
        template_summary = (
            f"Processed {edge_res.frames_processed} UAV frames using the "
            f"{edge_res.backend} backend; "
            f"merged {edge_res.raw_detection_count} raw observations into {len(merged)} unique "
            f"georeferenced objects ({counts.get('person', 0)} person, "
            f"{counts.get('vehicle', 0)} vehicle, {counts.get('building', 0)} building)."
        )

        # Optional Gemini operational summary (deterministic detections are never altered)
        summary_text = template_summary
        summary_source: str = "template"
        mode = "deterministic"
        notes = "Deterministic perception with template summary."

        if self._llm.mode == "gemini":
            system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
            user_prompt = (
                "Verified UAV perception facts:\n"
                + json.dumps(
                    {
                        "frames_processed": edge_res.frames_processed,
                        "raw_observations": edge_res.raw_detection_count,
                        "merged_objects": len(merged),
                        "counts_by_class": dict(counts),
                        "backend": edge_res.backend,
                        "provenance": state.provenance,
                    },
                    indent=2,
                )
                + "\n"
                + wrap_untrusted_data("mission_name", state.mission_name)
            )
            llm_res = self._llm.generate_json(system_prompt, user_prompt, max_output_tokens=256)
            if (
                llm_res.ok
                and llm_res.parsed_json
                and isinstance(llm_res.parsed_json.get("summary"), str)
            ):
                summary_text = llm_res.parsed_json["summary"].strip() or template_summary
                summary_source = "gemini"
                mode = "gemini"
                notes = f"Gemini visual summary ({llm_res.model})."
            else:
                mode = "template"
                notes = f"LLM degraded ({llm_res.error_category}); fell back to template summary."

        state.visual_summary = summary_text
        state.visual_summary_source = "gemini" if summary_source == "gemini" else "template"

        return {
            "mode": mode,
            "tools_used": [
                "EdgePipeline",
                "deduplicate_georef_detections",
                f"detector:{edge_res.backend}",
            ],
            "status": "completed",
            "input_summary": {
                "frame_stride": state.frame_stride,
                "edge_profile": state.edge_profile,
            },
            "output_summary": {
                "frames_processed": edge_res.frames_processed,
                "raw_detections": edge_res.raw_detection_count,
                "merged_detections": len(merged),
                "counts_by_class": dict(counts),
                "summary_source": state.visual_summary_source,
            },
            "notes": notes,
        }
