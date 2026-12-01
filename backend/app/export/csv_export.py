"""CSV exporter for georeferenced detections with spreadsheet formula-injection neutralization.

Inputs/Outputs:
- detections_to_csv(detections) -> UTF-8 CSV string with columns matching GeoJSON properties.
Conventions: Any text field starting with =, +, -, @, tab, or CR is prefixed with a single quote.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence

from backend.app.perception.types import GeorefDetection

CSV_COLUMNS = (
    "id",
    "class",
    "confidence",
    "bbox_x1_px",
    "bbox_y1_px",
    "bbox_x2_px",
    "bbox_y2_px",
    "lon_deg",
    "lat_deg",
    "frame_index",
    "video_time_s",
    "timestamp_utc",
    "source",
    "track_id",
    "georef_method",
    "altitude_agl_m",
    "pose_id",
    "severity",
    "basis",
    "zone_id",
    "provenance",
    "backend",
    "observation_count",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def neutralize_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection on string values while preserving numeric scalars."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def detections_to_csv(detections: Sequence[GeorefDetection]) -> str:
    """Serialize georeferenced detections to a formula-safe CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for det in detections:
        x1, y1, x2, y2 = det.bbox_px
        writer.writerow(
            [
                neutralize_csv_cell(det.id),
                neutralize_csv_cell(det.class_name),
                round(float(det.confidence), 4),
                round(float(x1), 2),
                round(float(y1), 2),
                round(float(x2), 2),
                round(float(y2), 2),
                round(float(det.lon_deg), 7),
                round(float(det.lat_deg), 7),
                int(det.frame_index),
                round(float(det.video_time_s), 3),
                neutralize_csv_cell(det.timestamp_utc),
                neutralize_csv_cell(det.source),
                int(det.track_id),
                neutralize_csv_cell(det.georef.method),
                round(float(det.georef.altitude_agl_m), 2),
                neutralize_csv_cell(det.georef.pose_id),
                neutralize_csv_cell(det.severity),
                neutralize_csv_cell(det.basis),
                neutralize_csv_cell(det.zone_id or ""),
                neutralize_csv_cell(det.provenance),
                neutralize_csv_cell(det.backend),
                int(det.observation_count),
            ]
        )
    return buf.getvalue()
