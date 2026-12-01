"""Aspect-ratio-preserving image letterboxing and exact bounding-box unletterboxing.

Inputs/Outputs:
- letterbox_image(img, target_size) -> (padded_img, scale, (pad_x, pad_y))
- unletterbox_boxes(boxes_xyxy, scale, pad_xy, orig_shape) -> boxes_xyxy in original pixel coords
Conventions: target_size is (width_px, height_px); orig_shape is (height_px, width_px).
"""

from __future__ import annotations

import cv2
import numpy as np


def letterbox_image(
    img: np.ndarray,
    target_size: tuple[int, int] = (640, 640),
    pad_color: tuple[int, int, int] = (114, 114, 114),
) -> tuple[np.ndarray, float, tuple[float, float]]:
    """Resize and pad an image while preserving aspect ratio.

    Returns:
        padded: Resized and padded image of shape (target_h, target_w, C).
        scale: Uniform scaling factor applied to original coordinates.
        pad_xy: Exact (pad_x, pad_y) top-left offset in target image pixels.
    """
    orig_h, orig_w = img.shape[:2]
    target_w, target_h = target_size
    if orig_h <= 0 or orig_w <= 0:
        raise ValueError("Input image must have positive dimensions")
    if target_w <= 0 or target_h <= 0:
        raise ValueError("target_size must have positive dimensions")

    scale = min(target_w / float(orig_w), target_h / float(orig_h))
    new_w = int(round(orig_w * scale))
    new_h = int(round(orig_h * scale))

    resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    dw = (target_w - new_w) / 2.0
    dh = (target_h - new_h) / 2.0
    left = int(round(dw - 0.1))
    right = target_w - new_w - left
    top = int(round(dh - 0.1))
    bottom = target_h - new_h - top

    padded = cv2.copyMakeBorder(
        resized,
        top,
        bottom,
        left,
        right,
        cv2.BORDER_CONSTANT,
        value=pad_color,
    )
    return padded, float(scale), (float(left), float(top))


def unletterbox_boxes(
    boxes_xyxy: np.ndarray,
    scale: float,
    pad_xy: tuple[float, float],
    orig_shape: tuple[int, int],
) -> np.ndarray:
    """Map [x1, y1, x2, y2] boxes from letterboxed space back to original image pixels.

    Args:
        boxes_xyxy: Array of shape (N, 4) in letterboxed pixel coordinates.
        scale: Scale factor returned by letterbox_image.
        pad_xy: (pad_x, pad_y) offset returned by letterbox_image.
        orig_shape: Original image (height_px, width_px).
    """
    if scale <= 0.0:
        raise ValueError("scale must be positive")
    arr = np.asarray(boxes_xyxy, dtype=np.float64)
    if arr.size == 0:
        return np.empty((0, 4), dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 4:
        raise ValueError("boxes_xyxy must have shape (N, 4)")

    pad_x, pad_y = pad_xy
    orig_h, orig_w = orig_shape

    unpadded = arr.copy()
    unpadded[:, [0, 2]] = (unpadded[:, [0, 2]] - pad_x) / scale
    unpadded[:, [1, 3]] = (unpadded[:, [1, 3]] - pad_y) / scale

    unpadded[:, [0, 2]] = np.clip(unpadded[:, [0, 2]], 0.0, float(orig_w))
    unpadded[:, [1, 3]] = np.clip(unpadded[:, [1, 3]], 0.0, float(orig_h))
    return unpadded
