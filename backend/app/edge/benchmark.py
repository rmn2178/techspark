"""Measured edge-pipeline benchmark runner writing docs/BENCHMARKS.md.

Inputs/Outputs: Runs EdgePipeline on data/demo/uav/mission_clip.mp4, measures per-stage latency,
total FPS, and peak RSS memory on the current host, and renders docs/BENCHMARKS.md.
Conventions: Only measured values are reported; Jetson profile is explicitly marked untested.
"""

from __future__ import annotations

import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from backend.app.core.constants import DEMO_DATA_DIR, DOCS_DIR
from backend.app.edge.pipeline import EdgePipeline
from backend.app.edge.profile import load_edge_profile


def _peak_rss_mb() -> float:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        psapi = ctypes.windll.psapi  # type: ignore[attr-defined]
        handle = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return float(counters.PeakWorkingSetSize) / (1024.0 * 1024.0)
        return 0.0

    import resource

    usage = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # On Linux ru_maxrss is in KiB; on macOS it is in bytes
    if sys.platform == "darwin":
        return usage / (1024.0 * 1024.0)
    return usage / 1024.0


def run_benchmark(
    *,
    profile_name: str = "cpu",
    demo_dir: Path = DEMO_DATA_DIR,
    write_markdown: bool = True,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Measure real per-stage latency, FPS, and peak RSS memory on this machine."""
    profile = load_edge_profile(profile_name)
    pipeline = EdgePipeline(profile=profile)

    uav_dir = demo_dir / "uav"
    res = pipeline.run(
        video_path=uav_dir / "mission_clip.mp4",
        telemetry_path=uav_dir / "telemetry.csv",
        camera_path=uav_dir / "camera.json",
    )

    total_s = max(res.timings_ms.total_ms / 1000.0, 1e-6)
    fps = res.frames_processed / total_s
    peak_rss_mb = _peak_rss_mb()

    summary: dict[str, Any] = {
        "timestamp_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "machine": {
            "os": f"{platform.system()} {platform.release()}",
            "arch": platform.machine(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count() or 1,
        },
        "profile": profile.name,
        "tested_on_device": profile.tested_on_device,
        "backend": res.backend,
        "frames_processed": res.frames_processed,
        "raw_detections": res.raw_detection_count,
        "georef_detections": len(res.georef_detections),
        "timings_ms": {
            "decode_ms": round(res.timings_ms.decode_ms, 2),
            "letterbox_ms": round(res.timings_ms.letterbox_ms, 2),
            "detect_ms": round(res.timings_ms.detect_ms, 2),
            "nms_ms": round(res.timings_ms.nms_ms, 2),
            "track_ms": round(res.timings_ms.track_ms, 2),
            "georef_ms": round(res.timings_ms.georef_ms, 2),
            "jsonl_ms": round(res.timings_ms.jsonl_ms, 2),
            "total_ms": round(res.timings_ms.total_ms, 2),
        },
        "throughput_fps": round(fps, 2),
        "peak_rss_mb": round(peak_rss_mb, 2),
        "command": "python3 -m backend.app.edge.benchmark",
    }

    if write_markdown:
        target = out_path or (DOCS_DIR / "BENCHMARKS.md")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_benchmarks_markdown(summary), encoding="utf-8")

    return summary


def render_benchmarks_markdown(summary: dict[str, Any]) -> str:
    """Format measured benchmark metrics as docs/BENCHMARKS.md."""
    m = summary["machine"]
    t = summary["timings_ms"]
    frames = max(1, int(summary["frames_processed"]))
    lines = [
        "# Edge Pipeline Benchmarks",
        "",
        "Measured on the host machine listed below using the simulated demo clip (`data/demo/uav/mission_clip.mp4`).",
        "The `jetson` profile in `configs/edge_profiles.yaml` is **not tested "
        "on physical Jetson hardware** (`tested_on_device: false`).",
        "",
        "## Host Environment",
        "",
        f"- **Timestamp (UTC):** `{summary['timestamp_utc']}`",
        f"- **OS / Kernel:** `{m['os']}`",
        f"- **Architecture:** `{m['arch']}`",
        f"- **CPU Cores:** `{m['cpu_count']}`",
        f"- **Python:** `{m['python']}`",
        f"- **Profile / Backend:** `{summary['profile']}` / `{summary['backend']}`",
        f"- **Command:** `{summary['command']}`",
        "",
        "## Per-Stage Latency",
        "",
        "| Stage | Total (ms) | Mean per frame (ms) |",
        "|-------|-----------:|--------------------:|",
        f"| Decode + stride | {t['decode_ms']:.2f} | {t['decode_ms'] / frames:.2f} |",
        f"| Letterbox | {t['letterbox_ms']:.2f} | {t['letterbox_ms'] / frames:.2f} |",
        f"| Detector inference | {t['detect_ms']:.2f} | {t['detect_ms'] / frames:.2f} |",
        f"| NMS | {t['nms_ms']:.2f} | {t['nms_ms'] / frames:.2f} |",
        f"| IoU Tracker | {t['track_ms']:.2f} | {t['track_ms'] / frames:.2f} |",
        f"| Georeferencing | {t['georef_ms']:.2f} | {t['georef_ms'] / frames:.2f} |",
        f"| JSONL Buffer | {t['jsonl_ms']:.2f} | {t['jsonl_ms'] / frames:.2f} |",
        f"| **Total** | **{t['total_ms']:.2f}** | **{t['total_ms'] / frames:.2f}** |",
        "",
        "## Throughput and Memory",
        "",
        f"- **Frames processed:** `{summary['frames_processed']}`",
        f"- **Georeferenced detections:** `{summary['georef_detections']}`",
        f"- **Measured throughput:** `{summary['throughput_fps']:.2f} FPS`",
        f"- **Peak RSS memory:** `{summary['peak_rss_mb']:.2f} MB`",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    result = run_benchmark(profile_name="cpu", write_markdown=True)
    print(
        f"Benchmark complete: {result['frames_processed']} frames in "
        f"{result['timings_ms']['total_ms']:.2f} ms ({result['throughput_fps']:.2f} FPS, "
        f"peak RSS {result['peak_rss_mb']:.2f} MB). Wrote docs/BENCHMARKS.md."
    )


if __name__ == "__main__":
    main()
