"""UAV video frame reader and telemetry CSV loader.

Inputs/Outputs:
- read_video_frames(video_path, frame_stride) -> list of (frame_index, video_time_s, frame_bgr)
- load_telemetry_csv(csv_path) -> dict[frame_index, FrameTelemetry]
Conventions: Uses OpenCV VideoCapture with bounded frame stride; timestamps in seconds.
"""

from __future__ import annotations

import csv
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from backend.app.perception.types import FrameTelemetry


def iter_video_frames(
    video_path: Path,
    frame_stride: int = 1,
    max_width_px: int | None = None,
) -> Iterator[tuple[int, float, np.ndarray]]:
    """Stream BGR frames from an MP4 video with configurable frame stride."""
    if frame_stride < 1:
        raise ValueError("frame_stride must be >= 1")
    if not video_path.is_file():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Unable to open video file: {video_path}")

    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 5.0)
        if fps <= 0.0:
            fps = 5.0
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            if idx % frame_stride == 0:
                if max_width_px is not None and frame.shape[1] > max_width_px:
                    scale = max_width_px / float(frame.shape[1])
                    new_h = max(1, int(round(frame.shape[0] * scale)))
                    frame = cv2.resize(frame, (max_width_px, new_h), interpolation=cv2.INTER_AREA)
                yield idx, round(idx / fps, 3), frame
            idx += 1
    finally:
        cap.release()


def read_video_frames(
    video_path: Path,
    frame_stride: int = 1,
    max_width_px: int | None = None,
) -> list[tuple[int, float, np.ndarray]]:
    """Read strided BGR frames from a video clip into memory."""
    return list(iter_video_frames(video_path, frame_stride=frame_stride, max_width_px=max_width_px))


def load_telemetry_csv(csv_path: Path) -> dict[int, FrameTelemetry]:
    """Load UAV telemetry CSV keyed by frame_index."""
    if not csv_path.is_file():
        raise FileNotFoundError(f"Telemetry CSV not found: {csv_path}")

    rows: dict[int, FrameTelemetry] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            telem = FrameTelemetry(
                t_s=float(row["t_s"]),
                frame_index=int(row["frame_index"]),
                lat_deg=float(row["lat_deg"]),
                lon_deg=float(row["lon_deg"]),
                alt_msl_m=float(row["alt_msl_m"]),
                rel_alt_m=float(row["rel_alt_m"]),
                yaw_deg=float(row["yaw_deg"]),
                pitch_deg=float(row["pitch_deg"]),
                roll_deg=float(row["roll_deg"]),
                gimbal_pitch_deg=float(row["gimbal_pitch_deg"]),
                gimbal_yaw_deg=float(row["gimbal_yaw_deg"]),
                gimbal_roll_deg=float(row["gimbal_roll_deg"]),
            )
            rows[telem.frame_index] = telem
    return rows
