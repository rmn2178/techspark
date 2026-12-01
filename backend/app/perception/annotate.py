"""Colour-blind-safe UAV video annotator and browser-playable H.264 MP4 encoder.

Inputs/Outputs:
- annotate_frame(frame_bgr, detections, telemetry, backend_label) -> annotated BGR frame
- encode_annotated_video(frames_bgr, out_path, fps) -> Path to H.264 yuv420p +faststart MP4
Conventions: Okabe-Ito colour-blind-safe palette with dark ink outlines for contrast.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

from backend.app.perception.types import FrameTelemetry, TrackedDetection

# Colour-blind-safe Okabe-Ito inspired BGR palette
CLASS_COLORS_BGR: dict[str, tuple[int, int, int]] = {
    "person": (0, 94, 213),  # Vermilion / signal orange
    "vehicle": (178, 114, 0),  # Sky / deep blue
    "building": (115, 158, 0),  # Bluish green
    "flooded_area": (180, 119, 31),
    "damaged_structure": (167, 121, 204),
}
DEFAULT_COLOR_BGR = (230, 159, 0)


def annotate_frame(
    frame_bgr: np.ndarray,
    detections: Sequence[TrackedDetection],
    telemetry: FrameTelemetry | None = None,
    *,
    backend_label: str = "reference",
    provenance_label: str = "SIMULATED",
) -> np.ndarray:
    """Draw colour-blind-safe boxes, class/track labels, and telemetry HUD on a frame."""
    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    for det in detections:
        x1, y1, x2, y2 = (int(round(v)) for v in det.bbox_px)
        color = CLASS_COLORS_BGR.get(det.class_name, DEFAULT_COLOR_BGR)
        # Ink outline + coloured inner stroke for contrast on any background
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (20, 20, 20), 3)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

        label = f"{det.class_name} #{det.track_id} {det.confidence:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        ly1 = max(24, y1 - th - 6)
        cv2.rectangle(canvas, (x1, ly1), (min(w - 1, x1 + tw + 6), ly1 + th + 6), (22, 25, 28), -1)
        cv2.putText(
            canvas,
            label,
            (x1 + 3, ly1 + th + 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (243, 240, 232),
            1,
            cv2.LINE_AA,
        )

    # Top HUD bar: timestamp, frame-centre coordinates, backend & provenance badge
    cv2.rectangle(canvas, (0, 0), (w, 22), (22, 25, 28), -1)
    if telemetry is not None:
        hud_text = (
            f"T+{telemetry.t_s:05.2f}s | CTR {telemetry.lat_deg:.5f}N, {telemetry.lon_deg:.5f}E "
            f"| AGL {telemetry.rel_alt_m:.0f}m | {backend_label.upper()} | {provenance_label}"
        )
    else:
        hud_text = f"FLOODLINE UAV | {backend_label.upper()} | {provenance_label}"

    cv2.putText(
        canvas,
        hud_text,
        (8, 15),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.40,
        (232, 230, 223),
        1,
        cv2.LINE_AA,
    )
    return canvas


def encode_annotated_video(
    frames_bgr: Sequence[np.ndarray],
    out_path: Path,
    fps: float = 5.0,
) -> Path:
    """Encode BGR frames to a browser-playable H.264 MP4 (yuv420p, +faststart)."""
    if not frames_bgr:
        raise ValueError("Cannot encode empty frame sequence")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames_bgr[0].shape[:2]
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{w}x{h}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-vcodec",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    proc = subprocess.Popen(  # noqa: S603
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    if proc.stdin is None:
        raise RuntimeError("ffmpeg stdin pipe failed to open")
    for frame in frames_bgr:
        proc.stdin.write(np.ascontiguousarray(frame).tobytes())
    proc.stdin.close()
    stderr_out = ""
    if proc.stderr is not None:
        stderr_out = proc.stderr.read().decode("utf-8", errors="ignore")
        proc.stderr.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg H.264 encoding failed ({ret}): {stderr_out[:400]}")
    return out_path
