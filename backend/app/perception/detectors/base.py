"""Detector protocol interface for pluggable UAV perception backends.

Inputs/Outputs: DetectorProtocol defining backend_name and detect(frame_bgr, frame_index, meta).
Conventions: Implementations return RawDetection instances in [x1, y1, x2, y2] pixel coordinates.
"""

from __future__ import annotations

from typing import Any, Protocol

import numpy as np

from backend.app.perception.types import RawDetection


class DetectorProtocol(Protocol):
    """Protocol satisfied by ONNX, Gemini, and deterministic reference detectors."""

    backend_name: str

    def detect(
        self,
        frame_bgr: np.ndarray,
        frame_index: int,
        meta: dict[str, Any] | None = None,
    ) -> list[RawDetection]:
        """Run object detection on a BGR frame and return pixel-space RawDetections."""
        ...
