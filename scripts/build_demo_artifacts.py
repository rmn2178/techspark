#!/usr/bin/env python3
"""Run the Floodline demo pipeline offline and verify generated mission artifacts.

Inputs: Demo data in data/demo/ and configuration in configs/.
Outputs: Verified GeoJSON, CSV, annotated MP4, WebVTT captions, and georef evaluation report.
Conventions: Runs fully offline in deterministic mode without requiring a Gemini API key.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    from backend.app.agents.orchestrator import MissionOrchestrator
    from backend.app.core.config import get_settings
    from backend.app.core.constants import DOCS_DIR
    from backend.app.eval.georef_montecarlo import run_monte_carlo
    from backend.app.eval.report import write_evaluation_report

    settings = get_settings()
    orchestrator = MissionOrchestrator(settings=settings)
    bundle = orchestrator.run_mission(render_video=True)

    feature_count = len(bundle.detections_geojson.get("features", []))
    csv_lines = [line for line in bundle.detections_csv.strip().splitlines() if line]
    if feature_count < 1:
        print("ERROR: Expected at least one GeoJSON detection feature.", file=sys.stderr)
        return 1
    if len(csv_lines) < 2:
        print("ERROR: Expected header + detection rows in CSV output.", file=sys.stderr)
        return 1
    video_path = bundle.annotated_video_path
    if video_path is None or not video_path.exists() or video_path.stat().st_size == 0:
        print(f"ERROR: Annotated video missing or empty: {video_path}", file=sys.stderr)
        return 1
    if not bundle.captions_vtt.startswith("WEBVTT"):
        print("ERROR: Captions output does not start with WEBVTT header.", file=sys.stderr)
        return 1

    eval_summary = run_monte_carlo()
    write_evaluation_report(eval_summary, DOCS_DIR / "EVALUATION_REPORT.md")
    print(
        f"Demo artifacts verified: run_id={bundle.run_id}, "
        f"features={feature_count}, csv_rows={len(csv_lines) - 1}, "
        f"video_bytes={video_path.stat().st_size}, "
        f"eval_met={eval_summary.get('conditions_passed', 'n/a')}/{eval_summary.get('conditions_total', 'n/a')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
