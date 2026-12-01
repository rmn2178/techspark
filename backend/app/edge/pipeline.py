"""Streaming edge perception pipeline with bounded JSONL buffering and stage timings.

Inputs/Outputs:
- EdgePipeline.run(video_path, telemetry_path, camera_path, jsonl_out_path) -> EdgeRunResult
Conventions: Streaming decode -> stride -> letterbox -> detector -> NMS -> tracker -> georef/JSONL.
"""

from __future__ import annotations

import json
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from backend.app.core.compat import model_to_dict
from backend.app.core.config import load_yaml_config
from backend.app.core.constants import DEFAULT_GEOREF_MAX_RANGE_M
from backend.app.edge.profile import EdgeProfile, load_edge_profile
from backend.app.geo.camera import load_camera, load_telemetry
from backend.app.geo.georef import pixels_to_ground_batch
from backend.app.perception.detectors.base import DetectorProtocol
from backend.app.perception.detectors.reference_detector import ReferenceCVDetector
from backend.app.perception.letterbox import letterbox_image
from backend.app.perception.nms import nms_boxes
from backend.app.perception.tracker import IoUTracker
from backend.app.perception.types import (
    GeorefDetection,
    GeorefMetadata,
    RawDetection,
    TrackedDetection,
)
from backend.app.perception.video_io import iter_video_frames

BASE_MISSION_TIME_UTC = datetime(2025, 12, 1, 6, 0, 0, tzinfo=UTC)


@dataclass
class StageTimingsMs:
    """Cumulative per-stage wall-clock latencies in milliseconds."""

    decode_ms: float = 0.0
    letterbox_ms: float = 0.0
    detect_ms: float = 0.0
    nms_ms: float = 0.0
    track_ms: float = 0.0
    georef_ms: float = 0.0
    jsonl_ms: float = 0.0

    @property
    def total_ms(self) -> float:
        return (
            self.decode_ms
            + self.letterbox_ms
            + self.detect_ms
            + self.nms_ms
            + self.track_ms
            + self.georef_ms
            + self.jsonl_ms
        )


@dataclass
class EdgeRunResult:
    """Output of a streaming edge pipeline pass."""

    profile_name: str
    backend: str
    frames_processed: int
    raw_detection_count: int
    georef_detections: list[GeorefDetection]
    tracked_by_frame: dict[int, list[TrackedDetection]]
    timings_ms: StageTimingsMs
    jsonl_buffer_tail: list[str] = field(default_factory=list)


class EdgePipeline:
    """Streaming UAV perception pipeline with bounded JSONL buffer."""

    def __init__(
        self,
        *,
        detector: DetectorProtocol | None = None,
        profile: EdgeProfile | None = None,
        jsonl_buffer_limit: int = 256,
        max_range_m: float = DEFAULT_GEOREF_MAX_RANGE_M,
    ) -> None:
        det_cfg = load_yaml_config("detector.yaml")
        self._profile = profile or load_edge_profile("cpu")
        self._detector: DetectorProtocol = detector or ReferenceCVDetector(
            confidence_threshold=float(det_cfg["detector"]["confidence_threshold"]),
            nms_iou_threshold=float(det_cfg["detector"]["nms_iou_threshold"]),
        )
        self._input_size = tuple(int(v) for v in det_cfg["detector"]["input_size_px"])
        self._nms_thresh = float(det_cfg["detector"]["nms_iou_threshold"])
        self._tracker = IoUTracker(
            iou_threshold=float(det_cfg["tracker"]["iou_match_threshold"]),
            max_missed_frames=int(det_cfg["tracker"]["max_missed_frames"]),
        )
        self._jsonl_buffer_limit = max(16, jsonl_buffer_limit)
        self._max_range_m = max_range_m

    def run(
        self,
        video_path: Path,
        telemetry_path: Path,
        camera_path: Path,
        *,
        frame_stride: int | None = None,
        jsonl_out_path: Path | None = None,
    ) -> EdgeRunResult:
        """Execute streaming decode -> letterbox -> detect -> NMS -> track -> georef -> JSONL."""
        stride = frame_stride if frame_stride is not None else self._profile.frame_stride
        camera = load_camera(camera_path)
        poses = {p.frame_index: p for p in load_telemetry(telemetry_path)}
        cam_raw = json.loads(camera_path.read_text(encoding="utf-8"))
        provenance = "real" if cam_raw.get("provenance") == "real" else "simulated"

        self._tracker.reset()
        timings = StageTimingsMs()
        georef_all: list[GeorefDetection] = []
        tracked_by_frame: dict[int, list[TrackedDetection]] = {}
        ring_buffer: deque[str] = deque(maxlen=self._jsonl_buffer_limit)

        out_fh = None
        if jsonl_out_path is not None:
            jsonl_out_path.parent.mkdir(parents=True, exist_ok=True)
            out_fh = jsonl_out_path.open("w", encoding="utf-8")

        frames_processed = 0
        raw_count = 0
        det_seq = 0

        try:
            frame_iter = iter_video_frames(
                video_path,
                frame_stride=stride,
                max_width_px=self._profile.max_width_px,
            )
            while True:
                t0 = time.perf_counter()
                try:
                    frame_idx, video_time_s, frame_bgr = next(frame_iter)
                except StopIteration:
                    break
                timings.decode_ms += (time.perf_counter() - t0) * 1000.0
                frames_processed += 1

                tracked, frame_raw_count = self._process_frame_detections(
                    frame_bgr, frame_idx, video_time_s, timings
                )
                raw_count += frame_raw_count
                tracked_by_frame[frame_idx] = tracked

                t5 = time.perf_counter()
                frame_georefs, det_seq = self._georef_frame_detections(
                    tracked=tracked,
                    pose=poses.get(frame_idx),
                    camera=camera,
                    frame_idx=frame_idx,
                    provenance=provenance,
                    det_seq=det_seq,
                )
                timings.georef_ms += (time.perf_counter() - t5) * 1000.0
                georef_all.extend(frame_georefs)

                self._record_jsonl(frame_georefs, ring_buffer, out_fh, timings)
        finally:
            if out_fh is not None:
                out_fh.close()

        return EdgeRunResult(
            profile_name=self._profile.name,
            backend=self._detector.backend_name,
            frames_processed=frames_processed,
            raw_detection_count=raw_count,
            georef_detections=georef_all,
            tracked_by_frame=tracked_by_frame,
            timings_ms=timings,
            jsonl_buffer_tail=list(ring_buffer),
        )

    def _process_frame_detections(
        self,
        frame_bgr: np.ndarray,
        frame_idx: int,
        video_time_s: float,
        timings: StageTimingsMs,
    ) -> tuple[list[TrackedDetection], int]:
        t1 = time.perf_counter()
        letterbox_image(
            frame_bgr,
            target_size=(self._input_size[0], self._input_size[1]),
        )
        timings.letterbox_ms += (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        raw_dets = self._detector.detect(
            frame_bgr, frame_idx, meta={"video_time_s": video_time_s}
        )
        timings.detect_ms += (time.perf_counter() - t2) * 1000.0

        t3 = time.perf_counter()
        nms_dets = self._apply_nms(raw_dets)
        timings.nms_ms += (time.perf_counter() - t3) * 1000.0

        t4 = time.perf_counter()
        tracked = self._tracker.update(nms_dets)
        timings.track_ms += (time.perf_counter() - t4) * 1000.0
        return tracked, len(raw_dets)

    def _georef_frame_detections(
        self,
        *,
        tracked: list[TrackedDetection],
        pose: Any,
        camera: Any,
        frame_idx: int,
        provenance: str,
        det_seq: int,
    ) -> tuple[list[GeorefDetection], int]:
        if pose is None or not tracked:
            return [], det_seq
        uv_batch = np.array([td.center_px for td in tracked], dtype=np.float64)
        geo_results = pixels_to_ground_batch(
            uv_batch,
            pose=pose,
            camera=camera,
            max_range_m=self._max_range_m,
        )
        ts_iso = (BASE_MISSION_TIME_UTC + timedelta(seconds=pose.t_s)).isoformat()
        ts_utc = ts_iso.replace("+00:00", "Z")
        frame_georefs: list[GeorefDetection] = []
        for td, geo_res in zip(tracked, geo_results, strict=True):
            det_seq += 1
            frame_georefs.append(
                GeorefDetection(
                    id=f"RAW-{det_seq:04d}",
                    class_name=td.class_name,
                    confidence=td.confidence,
                    bbox_px=td.bbox_px,
                    frame_index=frame_idx,
                    video_time_s=pose.t_s,
                    timestamp_utc=ts_utc,
                    source=td.source,
                    track_id=td.track_id,
                    lat_deg=round(float(geo_res.lat_deg), 7),
                    lon_deg=round(float(geo_res.lon_deg), 7),
                    georef=GeorefMetadata(
                        method="pinhole_flat_ground",
                        altitude_agl_m=pose.rel_alt_m,
                        pose_id=pose.pose_id,
                    ),
                    provenance=provenance,
                    backend=td.backend,
                )
            )
        return frame_georefs, det_seq

    @staticmethod
    def _record_jsonl(
        frame_georefs: list[GeorefDetection],
        ring_buffer: deque[str],
        out_fh: Any,
        timings: StageTimingsMs,
    ) -> None:
        t6 = time.perf_counter()
        for gd in frame_georefs:
            line = json.dumps(model_to_dict(gd), separators=(",", ":"))
            ring_buffer.append(line)
            if out_fh is not None:
                out_fh.write(line + "\n")
        timings.jsonl_ms += (time.perf_counter() - t6) * 1000.0

    def _apply_nms(self, detections: list[RawDetection]) -> list[RawDetection]:
        if len(detections) <= 1:
            return detections
        kept: list[RawDetection] = []
        for cls_name in sorted({d.class_name for d in detections}):
            cls_dets = [d for d in detections if d.class_name == cls_name]
            boxes = np.array([d.bbox_px for d in cls_dets], dtype=np.float64)
            scores = np.array([d.confidence for d in cls_dets], dtype=np.float64)
            for idx in nms_boxes(boxes, scores, iou_threshold=self._nms_thresh):
                kept.append(cls_dets[idx])
        return kept
