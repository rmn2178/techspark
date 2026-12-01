"""Printable one-page Situation Report (SITREP) data and CSP-safe HTML generator.

Inputs/Outputs:
- build_sitrep_data(state) -> structured JSON dict for /sitrep
- render_sitrep_html(state) -> clean, escaped, print-optimised HTML document (no inline styles/JS)
Conventions: All untrusted text is HTML-escaped; strictly obeys default-src 'self' CSP.
"""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

from backend.app.agents.state import MissionState


def build_sitrep_data(state: MissionState) -> dict[str, Any]:
    """Assemble structured SITREP summary dictionary from completed MissionState."""
    det_counts = Counter(d.class_name for d in state.detections)
    sev_counts = Counter(
        str(b.get("inundation_exposure", "none")) for b in state.building_exposures
    )
    return {
        "run_id": state.run_id,
        "mission_name": state.mission_name,
        "provenance": state.provenance,
        "detector_backend": state.detector_backend,
        "rationale_source": state.rationale_source,
        "before_timestamp_utc": state.before_timestamp_utc,
        "after_timestamp_utc": state.after_timestamp_utc,
        "flood_area_m2": round(state.flood_area_m2, 1),
        "detections_by_class": dict(det_counts),
        "buildings_by_inundation_exposure": dict(sev_counts),
        "blocked_roads_count": len(state.blocked_road_ids),
        "cutoff_buildings_count": len(state.cutoff_building_ids),
        "visual_summary": state.visual_summary,
        "top_zones": state.zones[:5],
        "assignments": state.assignments,
        "verifier_passed": bool(state.verifier_report.passed) if state.verifier_report else False,
    }


def render_sitrep_html(state: MissionState) -> str:
    """Render a print-optimised, WCAG-friendly, CSP-safe HTML situation report."""
    data = build_sitrep_data(state)
    esc = html.escape

    zone_rows = "\n".join(
        "<tr>"
        f"<td>{esc(str(z.get('zone_id', '')))}</td>"
        f"<td>{esc(str(z.get('name', '')))}</td>"
        f"<td>{float(z.get('score', 0.0)):.2f}</td>"
        f"<td>{int(z.get('estimated_exposed_people', 0))}</td>"
        f"<td>{'Cut-off (Boat/Air)' if z.get('isolated') else 'Road/Multi'}</td>"
        "</tr>"
        for z in data["top_zones"]
    )
    plan_rows = "\n".join(
        "<tr>"
        f"<td>{esc(str(a.get('unit_id', '')))}</td>"
        f"<td>{esc(str(a.get('zone_id', '')))}</td>"
        f"<td>{esc(str(a.get('mobility', '')))}</td>"
        f"<td>{float(a.get('route_distance_m', 0.0)):.0f} m</td>"
        f"<td>{float(a.get('eta_min', 0.0)):.1f} min</td>"
        f"<td>{esc(str(a.get('rationale', '')))} "
        f"[{esc(str(a.get('rationale_source', 'template')))}]</td>"
        "</tr>"
        for a in data["assignments"]
    )

    mission_meta = (
        f"<strong>Mission:</strong> {esc(data['mission_name'])} | "
        f"<strong>Run ID:</strong> {esc(data['run_id'])} | "
        f"<strong>Provenance:</strong> {esc(data['provenance'].upper())} | "
        f"<strong>Detector:</strong> {esc(data['detector_backend'])}"
    )
    sar_meta = (
        f"<strong>SAR Window:</strong> {esc(data['before_timestamp_utc'])} to "
        f"{esc(data['after_timestamp_utc'])} | "
        f"<strong>Verifier:</strong> {'PASSED' if data['verifier_passed'] else 'FAILED'}"
    )
    roads_summary = (
        f"Blocked roads: {data['blocked_roads_count']} | "
        f"Cut-off buildings: {data['cutoff_buildings_count']}"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Floodline SITREP — {esc(data['run_id'])}</title>
</head>
<body>
  <main>
    <header>
      <h1>Floodline Situation Report (SITREP)</h1>
      <p>{mission_meta}</p>
      <p>{sar_meta}</p>
    </header>
    <section aria-labelledby="sec-overview">
      <h2 id="sec-overview">Operational Summary</h2>
      <p>{esc(data['visual_summary'])}</p>
      <ul>
        <li>Flooded area (SAR inundation exposure): {data['flood_area_m2']:.1f} m&sup2;</li>
        <li>{roads_summary}</li>
        <li>Merged UAV detections: {esc(str(data['detections_by_class']))}</li>
      </ul>
    </section>
    <section aria-labelledby="sec-zones">
      <h2 id="sec-zones">Priority Zones (Occupancy figures are explicit planning assumptions)</h2>
      <table>
        <thead>
          <tr><th>Zone</th><th>Sector</th><th>Score</th><th>Est. Exposed</th><th>Access</th></tr>
        </thead>
        <tbody>
          {zone_rows or '<tr><td colspan="5">No priority zones identified.</td></tr>'}
        </tbody>
      </table>
    </section>
    <section aria-labelledby="sec-plan">
      <h2 id="sec-plan">Resource Deployment Plan</h2>
      <table>
        <thead>
          <tr>
            <th>Unit</th><th>Zone</th><th>Mobility</th>
            <th>Distance</th><th>ETA</th><th>Rationale</th>
          </tr>
        </thead>
        <tbody>
          {plan_rows or '<tr><td colspan="6">No assignments generated.</td></tr>'}
        </tbody>
      </table>
    </section>
  </main>
</body>
</html>
"""
