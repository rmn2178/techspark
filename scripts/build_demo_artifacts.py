#!/usr/bin/env python3
"""Run the Floodline demo pipeline offline and verify generated mission artifacts.

Inputs: Demo data in data/demo/ and configuration in configs/.
Outputs: Verified GeoJSON, CSV, annotated MP4, WebVTT captions, and georef evaluation report.
Conventions: Runs fully offline in deterministic mode without requiring a Gemini API key.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    from backend.app.agents.orchestrator import MissionOrchestrator
    from backend.app.core.config import get_settings
    from backend.app.eval.report import generate_evaluation_report

    settings = get_settings()
    orchestrator = MissionOrchestrator(settings=settings)
    result = orchestrator.run_demo_mission()

    geojson_str = result.detections_geojson
    csv_str = result.detections_csv
    vtt_str = result.captions_vtt
    video_path = Path(result.annotated_video_path)

    parsed_geojson = json.loads(geojson_str)
    feature_count = len(parsed_geojson.get("features", []))
    csv_lines = [line for line in csv_str.strip().splitlines() if line]
    if feature_count < 1:
        print("ERROR: Expected at least one GeoJSON detection feature.", file=sys.stderr)
        return 1
    if len(csv_lines) < 2:
        print("ERROR: Expected header + detection rows in CSV output.", file=sys.stderr)
        return 1
    if not video_path.exists() or video_path.stat().st_size == 0:
        print(f"ERROR: Annotated video missing or empty: {video_path}", file=sys.stderr)
        return 1
    if not vtt_str.startswith("WEBVTT"):
        print("ERROR: Captions output does not start with WEBVTT header.", file=sys.stderr)
        return 1

    eval_summary = generate_evaluation_report()
    print(
        f"Demo artifacts verified: run_id={result.run_id}, "
        f"features={feature_count}, csv_rows={len(csv_lines) - 1}, "
        f"video_bytes={video_path.stat().st_size}, "
        f"eval_met={eval_summary.get('conditions_met', 'n/a')}/"
        f"{eval_summary.get('conditions_total', 'n/a')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
