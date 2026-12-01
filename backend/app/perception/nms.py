"""Bounding-box Intersection-over-Union (IoU) and Non-Maximum Suppression (NMS).

Inputs/Outputs: Pure geometric functions operating on [x1, y1, x2, y2] pixel bounding boxes.
Conventions: Coordinates in pixels with x2 >= x1 and y2 >= y1.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def compute_iou(
    box_a: Sequence[float] | np.ndarray,
    box_b: Sequence[float] | np.ndarray,
) -> float:
    """Compute Intersection-over-Union between two [x1, y1, x2, y2] boxes."""
    ax1, ay1, ax2, ay2 = float(box_a[0]), float(box_a[1]), float(box_a[2]), float(box_a[3])
    bx1, by1, bx2, by2 = float(box_b[0]), float(box_b[1]), float(box_b[2]), float(box_b[3])

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    inter_w = max(0.0, ix2 - ix1)
    inter_h = max(0.0, iy2 - iy1)
    inter_area = inter_w * inter_h
    if inter_area <= 0.0:
        return 0.0

    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter_area
    if union <= 0.0:
        return 0.0
    return float(inter_area / union)


def nms_boxes(
    boxes: Sequence[Sequence[float]] | np.ndarray,
    scores: Sequence[float] | np.ndarray,
    iou_threshold: float = 0.45,
) -> list[int]:
    """Perform greedy Non-Maximum Suppression returning kept indices in descending score order."""
    boxes_arr = np.asarray(boxes, dtype=np.float64)
    scores_arr = np.asarray(scores, dtype=np.float64)
    if boxes_arr.size == 0 or scores_arr.size == 0:
        return []
    if boxes_arr.ndim != 2 or boxes_arr.shape[1] != 4:
        raise ValueError("boxes must have shape (N, 4)")
    if len(boxes_arr) != len(scores_arr):
        raise ValueError("boxes and scores must have the same length")

    order = np.argsort(-scores_arr, kind="mergesort")
    kept: list[int] = []

    while order.size > 0:
        current = int(order[0])
        kept.append(current)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(boxes_arr[current, 0], boxes_arr[rest, 0])
        yy1 = np.maximum(boxes_arr[current, 1], boxes_arr[rest, 1])
        xx2 = np.minimum(boxes_arr[current, 2], boxes_arr[rest, 2])
        yy2 = np.minimum(boxes_arr[current, 3], boxes_arr[rest, 3])

        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        area_curr = max(0.0, boxes_arr[current, 2] - boxes_arr[current, 0]) * max(
            0.0, boxes_arr[current, 3] - boxes_arr[current, 1]
        )
        area_rest = np.maximum(0.0, boxes_arr[rest, 2] - boxes_arr[rest, 0]) * np.maximum(
            0.0, boxes_arr[rest, 3] - boxes_arr[rest, 1]
        )
        union = area_curr + area_rest - inter
        ious = np.where(union > 0.0, inter / union, 0.0)
        order = rest[ious <= iou_threshold]

    return kept
