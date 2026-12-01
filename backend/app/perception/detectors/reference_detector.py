"""Deterministic computer-vision reference detector for simulated UAV frames.

Inputs/Outputs: Segments people, vehicles, and buildings directly from BGR aerial pixels via
colour-space and contour-shape analysis. Never reads ground_truth.json.
Conventions: Output labelled backend='reference'; uses configs/detector.yaml thresholds.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from backend.app.perception.nms import nms_boxes
from backend.app.perception.types import RawDetection


class ReferenceCVDetector:
    """Colour and contour-geometry detector for offline/simulated UAV video frames."""

    backend_name: str = "reference"

    def __init__(
        self,
        confidence_threshold: float = 0.35,
        nms_iou_threshold: float = 0.45,
    ) -> None:
        self._conf_thresh = confidence_threshold
        self._nms_thresh = nms_iou_threshold

    def detect(
        self,
        frame_bgr: np.ndarray,
        frame_index: int,
        meta: dict[str, Any] | None = None,
    ) -> list[RawDetection]:
        """Detect person, vehicle, and building signatures purely from image pixels."""
        if frame_bgr is None or frame_bgr.size == 0:
            return []

        candidates: list[RawDetection] = []
        candidates.extend(self._detect_people(frame_bgr, frame_index))
        candidates.extend(self._detect_vehicles(frame_bgr, frame_index))
        candidates.extend(self._detect_buildings(frame_bgr, frame_index))

        final: list[RawDetection] = []
        for cls_name in ("person", "vehicle", "building"):
            cls_dets = [
                d
                for d in candidates
                if d.class_name == cls_name and d.confidence >= self._conf_thresh
            ]
            if not cls_dets:
                continue
            boxes = np.array([d.bbox_px for d in cls_dets], dtype=np.float64)
            scores = np.array([d.confidence for d in cls_dets], dtype=np.float64)
            keep = nms_boxes(boxes, scores, iou_threshold=self._nms_thresh)
            final.extend(cls_dets[i] for i in keep)

        final.sort(key=lambda d: (-d.confidence, d.class_name, d.bbox_px[0]))
        return final

    def _detect_people(self, frame_bgr: np.ndarray, frame_index: int) -> list[RawDetection]:
        """Segment high-visibility orange/red circular signatures corresponding to people."""
        b = frame_bgr[:, :, 0].astype(np.int16)
        g = frame_bgr[:, :, 1].astype(np.int16)
        r = frame_bgr[:, :, 2].astype(np.int16)
        mask = ((r > 175) & (r - b > 110) & (g < 145)).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        dets: list[RawDetection] = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 40.0 or area > 1200.0:
                continue
            x, y, w, h = cv2.boundingRect(cnt)
            aspect = w / max(1.0, float(h))
            if not (0.55 <= aspect <= 1.8):
                continue
            perimeter = cv2.arcLength(cnt, True)
            circularity = (4.0 * np.pi * area / (perimeter * perimeter)) if perimeter > 0 else 0.0
            conf = min(0.96, max(0.55, 0.65 + 0.30 * min(1.0, circularity)))
            dets.append(
                RawDetection(
                    class_name="person",
                    confidence=round(float(conf), 4),
                    bbox_px=(float(x), float(y), float(x + w), float(y + h)),
                    frame_index=frame_index,
                    backend=self.backend_name,
                    source="uav_video",
                )
            )
        return dets

    def _detect_vehicles(self, frame_bgr: np.ndarray, frame_index: int) -> list[RawDetection]:
        """Segment bright, compact rectangular vehicle roofs (H.264-tolerant thresholds)."""
        b = frame_bgr[:, :, 0]
        g = frame_bgr[:, :, 1]
        r = frame_bgr[:, :, 2]
        mask = ((b > 180) & (g > 180) & (r > 190)).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        dets: list[RawDetection] = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 120.0 or area > 2600.0:
                continue
            x, y, w, h = cv2.boundingRect(cnt)
            fill_ratio = area / max(1.0, float(w * h))
            if fill_ratio < 0.55:
                continue
            conf = min(0.95, max(0.60, 0.65 + 0.25 * fill_ratio))
            dets.append(
                RawDetection(
                    class_name="vehicle",
                    confidence=round(float(conf), 4),
                    bbox_px=(float(x), float(y), float(x + w), float(y + h)),
                    frame_index=frame_index,
                    backend=self.backend_name,
                    source="uav_video",
                )
            )
        return dets

    def _detect_buildings(self, frame_bgr: np.ndarray, frame_index: int) -> list[RawDetection]:
        """Segment large rectangular building footprints."""
        b = frame_bgr[:, :, 0]
        g = frame_bgr[:, :, 1]
        r = frame_bgr[:, :, 2]
        mask = (
            (b >= 145) & (b <= 188) & (g >= 155) & (g <= 198) & (r >= 170) & (r <= 210)
        ).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        dets: list[RawDetection] = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 2800.0 or area > 45000.0:
                continue
            x, y, w, h = cv2.boundingRect(cnt)
            fill_ratio = area / max(1.0, float(w * h))
            if fill_ratio < 0.55:
                continue
            conf = min(0.94, max(0.62, 0.68 + 0.22 * fill_ratio))
            dets.append(
                RawDetection(
                    class_name="building",
                    confidence=round(float(conf), 4),
                    bbox_px=(float(x), float(y), float(x + w), float(y + h)),
                    frame_index=frame_index,
                    backend=self.backend_name,
                    source="uav_video",
                )
            )
        return dets
