"""Markdown report generator for georeferencing accuracy evaluation (D8).

Purpose:
    Format the structured output of run_monte_carlo() into a human-readable
    docs/EVALUATION_REPORT.md with provenance badges, noise model parameters,
    per-condition results table, and an honest verdict against the 10 m target.

Inputs/Outputs:
    - write_evaluation_report(report: dict[str, Any], out_md_path: Path) -> Path
    - CLI entrypoint (`python3 -m backend.app.eval.report`) writes docs/EVALUATION_REPORT.md.

Conventions & Units:
    - All error figures in metres (_m); provenance clearly labelled SIMULATED.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.app.core.constants import DOCS_DIR
from backend.app.eval.georef_montecarlo import run_monte_carlo


def write_evaluation_report(report: dict[str, Any], out_md_path: Path) -> Path:
    """Write a structured Markdown evaluation report to out_md_path."""
    out_md_path.parent.mkdir(parents=True, exist_ok=True)
    provenance_label = str(report.get("provenance", "simulated")).upper()
    target_m = float(report["target_mean_error_m"])
    noise = report["noise_model"]

    lines: list[str] = [
        "# Georeferencing Accuracy Evaluation Report (D8)",
        "",
        f"**Provenance:** `{provenance_label}` (Monte Carlo sensor-noise simulation; NOT field measurements)",
        f"**Verdict:** {report['verdict']}",
        (
            f"**Seed:** `{report['seed']}` · "
            f"**Trials per condition:** `{report['trials_per_condition']}` · "
            f"**Total trials:** `{report['total_trials']}`"
        ),
        f"**Target:** Mean horizontal positional error `<= {target_m:.1f} m`",
        "",
        "## Sensor Noise Model (1-sigma Gaussian)",
        "",
        "| Parameter | 1-sigma Value | Unit |",
        "|---|---:|---|",
        f"| GNSS horizontal (radial RMS) | {noise['gnss_horizontal_sigma_m']:.2f} | m |",
        f"| GNSS vertical | {noise['gnss_vertical_sigma_m']:.2f} | m |",
        f"| AGL altitude sensor | {noise['agl_altitude_sigma_m']:.2f} | m |",
        f"| Airframe yaw | {noise['yaw_sigma_deg']:.2f} | deg |",
        f"| Airframe pitch | {noise['pitch_sigma_deg']:.2f} | deg |",
        f"| Airframe roll | {noise['roll_sigma_deg']:.2f} | deg |",
        f"| Pixel detection centre | {noise['pixel_sigma_px']:.2f} | px |",
        "",
        "## Results by Flight Condition",
        "",
        (
            "| Altitude AGL (m) | Off-nadir (deg) | Valid Trials | Mean Error (m) "
            "| Median (m) | P95 (m) | RMSE (m) | Max (m) | Target <= 10.0 m |"
        ),
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]

    for cond in report["conditions"]:
        status = "PASS" if cond["meets_target"] else "FAIL"
        lines.append(
            f"| {cond['altitude_agl_m']:.1f} "
            f"| {cond['off_nadir_deg']:.1f} "
            f"| {cond['valid_trials']}/{cond['trials']} "
            f"| {cond['mean_error_m']:.3f} "
            f"| {cond['median_error_m']:.3f} "
            f"| {cond['p95_error_m']:.3f} "
            f"| {cond['rmse_m']:.3f} "
            f"| {cond['max_error_m']:.3f} "
            f"| {status} |"
        )

    lines.extend(
        [
            "",
            "## Methodology & Honest Notes",
            "",
        "- All horizontal errors are measured in metres on a WGS84 Azimuthal "
        "Equidistant local tangent plane (never in degrees).",
        "- Flat-ground intersection is assumed; terrain slope, lever-arm offsets, "
        "and rolling-shutter sync errors are not modelled here.",
        "- To evaluate real flight data with surveyed Ground-Control Points, "
        "run `backend/app/eval/georef_gcp.py` on a GCP CSV file.",
            "- Generated reproducibly via `python3 -m backend.app.eval.report`.",
            "",
        ]
    )

    out_md_path.write_text("\n".join(lines), encoding="utf-8")
    return out_md_path


def main() -> None:
    report = run_monte_carlo()
    out_path = DOCS_DIR / "EVALUATION_REPORT.md"
    write_evaluation_report(report, out_path)
    print(f"Wrote evaluation report to {out_path}")
    print(f"Verdict: {report['verdict']}")


if __name__ == "__main__":
    main()
