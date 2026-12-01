"""ONNX Runtime object detector with mandatory SHA-256 weight integrity verification.

Inputs/Outputs: Loads verified ONNX weights once, runs letterbox -> ORT -> unletterbox -> NMS.
Conventions: Raises ModelIntegrityError if weights are missing or fail SHA-256 verification.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort

from backend.app.core.errors import ModelIntegrityError
from backend.app.core.logging import get_logger
from backend.app.perception.letterbox import letterbox_image, unletterbox_boxes
from backend.app.perception.nms import nms_boxes
from backend.app.perception.types import RawDetection

logger = get_logger(__name__)

DEFAULT_CLASS_MAP: dict[int, str] = {
    0: "person",
    1: "vehicle",
    2: "building",
}


def compute_file_sha256(path: Path) -> str:
    """Compute hex SHA-256 digest of a file in bounded chunks."""
    if not path.is_file():
        raise ModelIntegrityError(f"Model weight file not found: {path.name}")
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_model_checksum(path: Path, expected_sha256: str) -> str:
    """Verify a model weight file against an expected SHA-256 hex digest."""
    expected = expected_sha256.strip().lower()
    if not expected:
        raise ModelIntegrityError(
            "Expected SHA-256 checksum must be provided before loading weights"
        )
    actual = compute_file_sha256(path)
    if actual != expected:
        raise ModelIntegrityError(
            f"SHA-256 checksum mismatch for {path.name}",
            details={"expected_prefix": expected[:12], "actual_prefix": actual[:12]},
        )
    return actual


class OnnxDetector:
    """Edge/offline ONNX Runtime detector with checksum-gated session creation."""

    backend_name: str = "onnx"

    def __init__(
        self,
        model_path: Path,
        expected_sha256: str,
        *,
        providers: Sequence[str] | None = None,
        input_size_px: tuple[int, int] = (640, 640),
        confidence_threshold: float = 0.35,
        nms_iou_threshold: float = 0.45,
        class_map: dict[int, str] | None = None,
    ) -> None:
        self._model_path = Path(model_path)
        self._input_size_px = input_size_px
        self._conf_thresh = confidence_threshold
        self._nms_thresh = nms_iou_threshold
        self._class_map = class_map or dict(DEFAULT_CLASS_MAP)

        verify_model_checksum(self._model_path, expected_sha256)

        available = set(ort.get_available_providers())
        requested = list(providers or ["CPUExecutionProvider"])
        selected = [p for p in requested if p in available] or ["CPUExecutionProvider"]

        try:
            self._session = ort.InferenceSession(
                str(self._model_path),
                providers=selected,
            )
        except Exception as exc:  # noqa: BLE001
            raise ModelIntegrityError(
                f"Failed to initialize ONNX session: {type(exc).__name__}"
            ) from exc

        self._input_name = self._session.get_inputs()[0].name
        self._providers = selected
        logger.info(
            "ONNX detector initialized",
            extra={"extra_fields": {"providers": selected, "input_size_px": list(input_size_px)}},
        )

    @property
    def active_providers(self) -> list[str]:
        return list(self._providers)

    def warmup(self) -> None:
        """Run a single zero-tensor forward pass to warm up the ONNX Runtime session."""
        w, h = self._input_size_px
        dummy = np.zeros((1, 3, h, w), dtype=np.float32)
        self._session.run(None, {self._input_name: dummy})

    def detect(
        self,
        frame_bgr: np.ndarray,
        frame_index: int,
        meta: dict[str, Any] | None = None,
    ) -> list[RawDetection]:
        """Run letterbox -> ONNX inference -> unletterbox -> per-class NMS."""
        orig_h, orig_w = frame_bgr.shape[:2]
        padded, scale, pad_xy = letterbox_image(frame_bgr, target_size=self._input_size_px)

        rgb = padded[:, :, ::-1].astype(np.float32) / 255.0
        chw = np.transpose(rgb, (2, 0, 1))
        tensor = np.expand_dims(chw, axis=0)

        outputs = self._session.run(None, {self._input_name: tensor})
        raw = np.asarray(outputs[0], dtype=np.float64)
        return self._postprocess(raw, scale, pad_xy, (orig_h, orig_w), frame_index)

    def _postprocess(
        self,
        raw: np.ndarray,
        scale: float,
        pad_xy: tuple[float, float],
        orig_shape: tuple[int, int],
        frame_index: int,
    ) -> list[RawDetection]:
        """Decode [1, N, 6] (x1, y1, x2, y2, score, class_id) output tensor."""
        if raw.ndim == 3 and raw.shape[0] == 1:
            preds = raw[0]
        elif raw.ndim == 2:
            preds = raw
        else:
            return []

        if preds.size == 0 or preds.shape[1] < 6:
            return []

        mask = preds[:, 4] >= self._conf_thresh
        preds = preds[mask]
        if preds.size == 0:
            return []

        boxes_orig = unletterbox_boxes(preds[:, :4], scale, pad_xy, orig_shape)
        scores = preds[:, 4]
        cls_ids = preds[:, 5].astype(int)

        detections: list[RawDetection] = []
        for cls_id in sorted(set(cls_ids.tolist())):
            cls_name = self._class_map.get(cls_id)
            if not cls_name:
                continue
            cls_mask = cls_ids == cls_id
            cls_boxes = boxes_orig[cls_mask]
            cls_scores = scores[cls_mask]
            keep = nms_boxes(cls_boxes, cls_scores, iou_threshold=self._nms_thresh)
            for idx in keep:
                x1, y1, x2, y2 = cls_boxes[idx].tolist()
                if x2 <= x1 or y2 <= y1:
                    continue
                detections.append(
                    RawDetection(
                        class_name=cls_name,
                        confidence=round(float(cls_scores[idx]), 4),
                        bbox_px=(round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)),
                        frame_index=frame_index,
                        backend=self.backend_name,
                        source="uav_video",
                    )
                )
        return detections
