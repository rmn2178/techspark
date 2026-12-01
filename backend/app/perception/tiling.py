"""Overlapping image tiling and tile-detection merging for small aerial objects.

Inputs/Outputs:
- slice_tiles(img, tile_size, overlap) -> list of (tile_img, x_offset_px, y_offset_px)
- merge_tile_detections(tile_results, iou_threshold) -> deduplicated full-frame RawDetections
Conventions: Pixel offsets are top-left origins in the full frame.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from backend.app.perception.nms import nms_boxes
from backend.app.perception.types import RawDetection


def slice_tiles(
    img: np.ndarray,
    tile_size: int = 320,
    overlap: float = 0.2,
) -> list[tuple[np.ndarray, int, int]]:
    """Slice an image into overlapping square tiles covering the entire frame."""
    if tile_size <= 0:
        raise ValueError("tile_size must be positive")
    if not (0.0 <= overlap < 1.0):
        raise ValueError("overlap must be in [0.0, 1.0)")

    height, width = img.shape[:2]
    stride = max(1, int(round(tile_size * (1.0 - overlap))))

    xs = _tile_starts(width, tile_size, stride)
    ys = _tile_starts(height, tile_size, stride)

    tiles: list[tuple[np.ndarray, int, int]] = []
    for y0 in ys:
        y1 = min(height, y0 + tile_size)
        for x0 in xs:
            x1 = min(width, x0 + tile_size)
            tiles.append((img[y0:y1, x0:x1], x0, y0))
    return tiles


def _tile_starts(length: int, tile_size: int, stride: int) -> list[int]:
    if length <= tile_size:
        return [0]
    starts = list(range(0, max(1, length - tile_size + 1), stride))
    last_start = length - tile_size
    if starts[-1] != last_start:
        starts.append(last_start)
    return starts


def merge_tile_detections(
    tile_detections: Sequence[tuple[Sequence[RawDetection], int, int]],
    iou_threshold: float = 0.45,
) -> list[RawDetection]:
    """Shift tile-local detections to full-frame coordinates and apply per-class NMS."""
    shifted: list[RawDetection] = []
    for dets, x_off, y_off in tile_detections:
        for det in dets:
            x1, y1, x2, y2 = det.bbox_px
            shifted.append(
                RawDetection(
                    class_name=det.class_name,
                    confidence=det.confidence,
                    bbox_px=(x1 + x_off, y1 + y_off, x2 + x_off, y2 + y_off),
                    frame_index=det.frame_index,
                    backend=det.backend,
                    source=det.source,
                )
            )

    if not shifted:
        return []

    merged: list[RawDetection] = []
    classes = sorted({d.class_name for d in shifted})
    for cls_name in classes:
        cls_dets = [d for d in shifted if d.class_name == cls_name]
        boxes = np.array([d.bbox_px for d in cls_dets], dtype=np.float64)
        scores = np.array([d.confidence for d in cls_dets], dtype=np.float64)
        keep_idx = nms_boxes(boxes, scores, iou_threshold=iou_threshold)
        merged.extend(cls_dets[i] for i in keep_idx)

    merged.sort(key=lambda d: (-d.confidence, d.class_name, d.bbox_px[0]))
    return merged
