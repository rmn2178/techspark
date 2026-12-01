"""Gemini multimodal vision detector with strict box validation and failure isolation.

Inputs/Outputs: Calls google.genai.Client when configured; returns validated RawDetections or empty
list with explicit error classification on timeout, quota, auth, or malformed JSON.
Conventions: Never fabricates detections on failure; rejects boxes outside image bounds.
"""

from __future__ import annotations

import json
from typing import Any

import cv2
import numpy as np

from backend.app.core.constants import DEFAULT_GEMINI_TIMEOUT_S
from backend.app.core.logging import get_logger
from backend.app.perception.types import RawDetection

logger = get_logger(__name__)

ALLOWED_CLASSES = frozenset({"person", "vehicle", "building", "flooded_area", "damaged_structure"})


class GeminiVisionError(Exception):
    """Typed failure from Gemini vision inference with explicit failure category."""

    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category
        self.message = message


def _parse_box_to_pixels(
    box_2d: Any, img_width_px: int, img_height_px: int
) -> tuple[float, float, float, float] | None:
    if not isinstance(box_2d, list) or len(box_2d) != 4:
        return None
    try:
        ymin, xmin, ymax, xmax = (float(v) for v in box_2d)
    except (TypeError, ValueError):
        return None

    # Reject completely out-of-image or inverted coordinates
    if xmax <= 0.0 or ymax <= 0.0 or xmin >= 1000.0 or ymin >= 1000.0:
        return None
    if xmin >= xmax or ymin >= ymax:
        return None

    x1 = max(0.0, min(float(img_width_px), (xmin / 1000.0) * img_width_px))
    y1 = max(0.0, min(float(img_height_px), (ymin / 1000.0) * img_height_px))
    x2 = max(0.0, min(float(img_width_px), (xmax / 1000.0) * img_width_px))
    y2 = max(0.0, min(float(img_height_px), (ymax / 1000.0) * img_height_px))
    if x2 <= x1 or y2 <= y1:
        return None
    return (round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2))


def _parse_detection_item(
    item: Any,
    *,
    img_width_px: int,
    img_height_px: int,
    frame_index: int,
    confidence_threshold: float,
) -> RawDetection | None:
    if not isinstance(item, dict):
        return None
    cls_name = str(item.get("class", item.get("class_name", ""))).strip().lower()
    if cls_name not in ALLOWED_CLASSES:
        return None
    try:
        conf = float(item.get("confidence", 0.0))
    except (TypeError, ValueError):
        return None
    if conf < confidence_threshold or conf > 1.0:
        return None

    bbox_px = _parse_box_to_pixels(item.get("box_2d"), img_width_px, img_height_px)
    if bbox_px is None:
        return None

    return RawDetection(
        class_name=cls_name,
        confidence=round(conf, 4),
        bbox_px=bbox_px,
        frame_index=frame_index,
        backend="gemini",
        source="uav_video",
    )


def parse_gemini_detection_json(
    raw_text: str,
    *,
    img_width_px: int,
    img_height_px: int,
    frame_index: int,
    confidence_threshold: float = 0.35,
) -> list[RawDetection]:
    """Parse and strictly validate Gemini vision JSON output.

    Supports normalized 0..1000 Gemini box_2d [ymin, xmin, ymax, xmax] format.
    Rejects out-of-image boxes and unknown classes; raises GeminiVisionError on malformed JSON.
    """
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise GeminiVisionError(
            "malformed_json", "Gemini returned non-JSON detection output"
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("detections"), list):
        raise GeminiVisionError(
            "malformed_json", "Gemini detection payload missing 'detections' list"
        )

    validated: list[RawDetection] = []
    for item in payload["detections"]:
        det = _parse_detection_item(
            item,
            img_width_px=img_width_px,
            img_height_px=img_height_px,
            frame_index=frame_index,
            confidence_threshold=confidence_threshold,
        )
        if det is not None:
            validated.append(det)
    return validated


class GeminiDetector:
    """Multimodal Gemini vision detector with explicit error categorization."""

    backend_name: str = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        timeout_s: float = DEFAULT_GEMINI_TIMEOUT_S,
        confidence_threshold: float = 0.35,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout_s = timeout_s
        self._conf_thresh = confidence_threshold
        self._client = client
        self.last_error_category: str | None = None
        self.last_status: str = "ready"

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key.strip():
            raise GeminiVisionError("auth", "GEMINI_API_KEY is not configured")
        try:
            from google import genai  # type: ignore[import-not-found]
        except ImportError as exc:
            raise GeminiVisionError("sdk_unavailable", "google-genai SDK is not installed") from exc
        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def detect(
        self,
        frame_bgr: np.ndarray,
        frame_index: int,
        meta: dict[str, Any] | None = None,
    ) -> list[RawDetection]:
        """Run Gemini vision detection; never fabricates findings on failure."""
        self.last_error_category = None
        h, w = frame_bgr.shape[:2]
        ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            self.last_error_category = "encoding"
            self.last_status = "degraded"
            return []

        prompt = (
            "Detect visible people, vehicles, buildings, flooded areas, and damaged structures "
            "in this aerial UAV frame. Return strict JSON: "
            '{"detections": [{"class": "person|vehicle|building|flooded_area|damaged_structure", '
            '"confidence": 0.0-1.0, "box_2d": [ymin, xmin, ymax, xmax]}]}. '
            "Coordinates must be normalized 0..1000. Return empty list if uncertain."
        )

        try:
            client = self._get_client()
            raw_text = self._invoke_model(client, bytes(buf), prompt)
            dets = parse_gemini_detection_json(
                raw_text,
                img_width_px=w,
                img_height_px=h,
                frame_index=frame_index,
                confidence_threshold=self._conf_thresh,
            )
            self.last_status = "ok"
            return dets
        except GeminiVisionError as exc:
            self.last_error_category = exc.category
            self.last_status = f"degraded:{exc.category}"
            logger.warning(
                "Gemini vision detector degraded",
                extra={"extra_fields": {"category": exc.category, "frame_index": frame_index}},
            )
            return []
        except TimeoutError:
            self.last_error_category = "timeout"
            self.last_status = "degraded:timeout"
            return []
        except Exception as exc:  # noqa: BLE001
            category = _classify_exception(exc)
            self.last_error_category = category
            self.last_status = f"degraded:{category}"
            logger.warning(
                "Gemini vision detector call failed",
                extra={"extra_fields": {"category": category, "error_type": type(exc).__name__}},
            )
            return []

    def _invoke_model(self, client: Any, jpeg_bytes: bytes, prompt: str) -> str:
        """Invoke google.genai client (or injected fake client in tests)."""
        if hasattr(client, "generate_vision_json"):
            return str(client.generate_vision_json(jpeg_bytes, prompt, timeout_s=self._timeout_s))

        from google.genai import types  # type: ignore[import-not-found]

        response = client.models.generate_content(
            model=self._model,
            contents=[
                prompt,
                types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        return str(getattr(response, "text", "") or "")


def _classify_exception(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {exc}".lower()
    if "timeout" in msg or "deadline" in msg:
        return "timeout"
    if "quota" in msg or "429" in msg or "resource_exhausted" in msg:
        return "quota"
    if "auth" in msg or "401" in msg or "403" in msg or "api key" in msg or "permission" in msg:
        return "auth"
    return "service_error"
