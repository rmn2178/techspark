"""WebVTT accessible caption track generator for UAV mission detections.

Inputs/Outputs: Converts per-frame detection summaries into a valid WebVTT string.
Conventions: Timestamps formatted as HH:MM:SS.mmm per W3C WebVTT specification.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from backend.app.perception.types import GeorefDetection


def _format_vtt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def generate_webvtt(
    detections: Sequence[GeorefDetection],
    *,
    cue_duration_s: float = 0.6,
) -> str:
    """Generate a WebVTT text description track summarizing detections over video time."""
    lines: list[str] = ["WEBVTT", ""]
    if not detections:
        lines.extend(
            [
                "00:00:00.000 --> 00:00:02.000",
                "No detections recorded in this mission clip.",
                "",
            ]
        )
        return "\n".join(lines)

    by_time: dict[float, list[GeorefDetection]] = {}
    for det in detections:
        by_time.setdefault(round(det.video_time_s, 3), []).append(det)

    times = sorted(by_time.keys())
    for idx, t_start in enumerate(times):
        t_end = times[idx + 1] if idx + 1 < len(times) else t_start + cue_duration_s
        if t_end <= t_start:
            t_end = t_start + cue_duration_s
        group = by_time[t_start]
        counts = Counter(d.class_name for d in group)
        parts = [f"{cnt} {cls}" for cls, cnt in sorted(counts.items())]
        coords = f"{group[0].lat_deg:.4f}N, {group[0].lon_deg:.4f}E"
        lines.append(f"{_format_vtt_time(t_start)} --> {_format_vtt_time(t_end)}")
        lines.append(f"Detected {', '.join(parts)} near {coords}.")
        lines.append("")

    return "\n".join(lines)
