"""Unit tests for perception: letterbox, NMS, tiling, tracker, dedupe, detectors, video, VTT."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from backend.app.core.constants import DEMO_DATA_DIR
from backend.app.core.errors import ModelIntegrityError
from backend.app.perception.annotate import annotate_frame, encode_annotated_video
from backend.app.perception.captions import generate_webvtt
from backend.app.perception.dedupe import deduplicate_georef_detections
from backend.app.perception.detectors.gemini_detector import (
    GeminiDetector,
    parse_gemini_detection_json,
)
from backend.app.perception.detectors.onnx_detector import OnnxDetector, verify_model_checksum
from backend.app.perception.detectors.reference_detector import ReferenceCVDetector
from backend.app.perception.letterbox import letterbox_image, unletterbox_boxes
from backend.app.perception.nms import compute_iou, nms_boxes
from backend.app.perception.tiling import merge_tile_detections, slice_tiles
from backend.app.perception.tracker import IoUTracker
from backend.app.perception.types import (
    GeorefDetection,
    GeorefMetadata,
    RawDetection,
    TrackedDetection,
)
from backend.app.perception.video_io import load_telemetry_csv, read_video_frames


class TestPerceptionPrimitives(unittest.TestCase):
    def test_letterbox_exact_roundtrip(self) -> None:
        img = np.zeros((360, 640, 3), dtype=np.uint8)
        padded, scale, pad_xy = letterbox_image(img, target_size=(640, 640))
        self.assertEqual(padded.shape, (640, 640, 3))

        orig_boxes = np.array([[10.0, 20.0, 110.0, 140.0], [300.0, 150.0, 420.0, 280.0]])
        pad_x, pad_y = pad_xy
        lb_boxes = orig_boxes.copy()
        lb_boxes[:, [0, 2]] = lb_boxes[:, [0, 2]] * scale + pad_x
        lb_boxes[:, [1, 3]] = lb_boxes[:, [1, 3]] * scale + pad_y

        recovered = unletterbox_boxes(lb_boxes, scale, pad_xy, orig_shape=(360, 640))
        np.testing.assert_allclose(recovered, orig_boxes, atol=1e-6)

    def test_iou_and_nms(self) -> None:
        self.assertAlmostEqual(compute_iou([0, 0, 10, 10], [0, 0, 10, 10]), 1.0)
        self.assertAlmostEqual(compute_iou([0, 0, 10, 10], [20, 20, 30, 30]), 0.0)

        boxes = [
            [10, 10, 50, 50],
            [12, 12, 52, 52],  # high overlap with box 0
            [200, 200, 240, 240],
        ]
        scores = [0.9, 0.7, 0.8]
        kept = nms_boxes(boxes, scores, iou_threshold=0.45)
        self.assertEqual(kept, [0, 2])

    def test_tiling_and_merge(self) -> None:
        img = np.zeros((360, 640, 3), dtype=np.uint8)
        tiles = slice_tiles(img, tile_size=320, overlap=0.2)
        self.assertGreaterEqual(len(tiles), 4)

        det_a = RawDetection(
            class_name="person", confidence=0.85, bbox_px=(10, 10, 30, 30), frame_index=0
        )
        det_b = RawDetection(
            class_name="person", confidence=0.70, bbox_px=(12, 11, 31, 31), frame_index=0
        )
        merged = merge_tile_detections([([det_a], 100, 50), ([det_b], 100, 50)], iou_threshold=0.45)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].bbox_px, (110.0, 60.0, 130.0, 80.0))

    def test_iou_tracker_persists_ids(self) -> None:
        tracker = IoUTracker(iou_threshold=0.25, max_missed_frames=3)
        f0 = tracker.update(
            [
                RawDetection(
                    class_name="vehicle",
                    confidence=0.8,
                    bbox_px=(100, 100, 140, 140),
                    frame_index=0,
                )
            ]
        )
        f1 = tracker.update(
            [
                RawDetection(
                    class_name="vehicle",
                    confidence=0.82,
                    bbox_px=(104, 102, 144, 142),
                    frame_index=1,
                )
            ]
        )
        self.assertEqual(len(f0), 1)
        self.assertEqual(len(f1), 1)
        self.assertEqual(f0[0].track_id, f1[0].track_id)

    def test_spatial_dedupe_counts_object_once_across_30_frames(self) -> None:
        dets = [
            GeorefDetection(
                id=f"RAW-{i:03d}",
                class_name="person",
                confidence=0.80 + (i % 5) * 0.01,
                bbox_px=(100.0, 100.0, 116.0, 116.0),
                frame_index=i,
                video_time_s=round(i * 0.2, 2),
                timestamp_utc=f"2025-12-01T06:00:{i:02d}Z",
                track_id=1,
                lat_deg=13.0050 + i * 1e-7,  # < 1m drift across 30 frames
                lon_deg=80.2450 + i * 1e-7,
                georef=GeorefMetadata(altitude_agl_m=90.0, pose_id=f"pose-{i:04d}"),
            )
            for i in range(30)
        ]
        # Add a second distinct class at the exact same location
        dets.append(
            GeorefDetection(
                id="RAW-VEH",
                class_name="vehicle",
                confidence=0.90,
                bbox_px=(100.0, 100.0, 130.0, 130.0),
                frame_index=0,
                video_time_s=0.0,
                timestamp_utc="2025-12-01T06:00:00Z",
                track_id=2,
                lat_deg=13.0050,
                lon_deg=80.2450,
                georef=GeorefMetadata(altitude_agl_m=90.0, pose_id="pose-0000"),
            )
        )
        merged = deduplicate_georef_detections(
            dets, radius_by_class_m={"person": 6.0, "vehicle": 8.0}
        )
        persons = [d for d in merged if d.class_name == "person"]
        vehicles = [d for d in merged if d.class_name == "vehicle"]
        self.assertEqual(len(persons), 1)
        self.assertEqual(persons[0].observation_count, 30)
        self.assertEqual(len(vehicles), 1)

    def test_onnx_missing_and_bad_checksum_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.onnx"
            with self.assertRaises(ModelIntegrityError):
                OnnxDetector(missing, expected_sha256="0" * 64)

            dummy = Path(tmp) / "dummy.onnx"
            dummy.write_bytes(b"not-real-weights")
            with self.assertRaises(ModelIntegrityError):
                verify_model_checksum(dummy, expected_sha256="f" * 64)

    def test_reference_detector_and_video_annotation_and_vtt(self) -> None:
        frames = read_video_frames(DEMO_DATA_DIR / "uav" / "mission_clip.mp4", frame_stride=5)
        telemetry = load_telemetry_csv(DEMO_DATA_DIR / "uav" / "telemetry.csv")
        detector = ReferenceCVDetector()

        annotated_frames = []
        found_classes: set[str] = set()
        for f_idx, _t_s, frame_bgr in frames:
            raw = detector.detect(frame_bgr, f_idx)
            for d in raw:
                found_classes.add(d.class_name)
                self.assertEqual(d.backend, "reference")
            tracked = [
                TrackedDetection(
                    class_name=d.class_name,
                    confidence=d.confidence,
                    bbox_px=d.bbox_px,
                    frame_index=d.frame_index,
                    backend=d.backend,
                    source=d.source,
                    track_id=i + 1,
                )
                for i, d in enumerate(raw)
            ]
            annotated_frames.append(annotate_frame(frame_bgr, tracked, telemetry.get(f_idx)))

        self.assertTrue({"person", "building"}.issubset(found_classes))
        # Also verify vehicle segmentation on a synthetic aerial frame containing all 3 classes
        synth = np.full((360, 640, 3), (125, 138, 128), dtype=np.uint8)
        cv2.circle(synth, (100, 100), 10, (30, 85, 235), -1)
        cv2.rectangle(synth, (200, 100), (230, 130), (220, 220, 235), -1)
        cv2.rectangle(synth, (350, 100), (450, 200), (165, 175, 190), -1)
        synth_classes = {d.class_name for d in detector.detect(synth, 0)}
        self.assertEqual(synth_classes, {"person", "vehicle", "building"})

        with tempfile.TemporaryDirectory() as tmp:
            out_mp4 = encode_annotated_video(annotated_frames, Path(tmp) / "out.mp4", fps=5.0)
            self.assertTrue(out_mp4.is_file())
            self.assertGreater(out_mp4.stat().st_size, 1000)
            cap = cv2.VideoCapture(str(out_mp4))
            self.assertTrue(cap.isOpened())
            ok, read_back = cap.read()
            cap.release()
            self.assertTrue(ok)
            self.assertEqual(read_back.shape[:2], (360, 640))

        vtt = generate_webvtt([])
        self.assertTrue(vtt.startswith("WEBVTT"))

    def test_gemini_detector_validation_and_error_categories(self) -> None:
        raw_json = json.dumps(
            {
                "detections": [
                    {"class": "person", "confidence": 0.9, "box_2d": [100, 100, 200, 200]},
                    # Out of bounds
                    {"class": "person", "confidence": 0.9, "box_2d": [1200, 1200, 1400, 1400]},
                    {"class": "unknown_thing", "confidence": 0.9, "box_2d": [10, 10, 50, 50]},
                ]
            }
        )
        parsed = parse_gemini_detection_json(
            raw_json, img_width_px=640, img_height_px=360, frame_index=0
        )
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].class_name, "person")

        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        for exc, expected_cat in [
            (TimeoutError("deadline exceeded"), "timeout"),
            (RuntimeError("429 RESOURCE_EXHAUSTED quota"), "quota"),
            (RuntimeError("401 invalid API key"), "auth"),
        ]:
            class _FailingClient:
                def __init__(self, e: Exception) -> None:
                    self._e = e

                def generate_vision_json(self, *_a: object, **_k: object) -> str:
                    raise self._e

            det = GeminiDetector(api_key="dummy", client=_FailingClient(exc))
            out = det.detect(frame, 0)
            self.assertEqual(out, [])
            self.assertEqual(det.last_error_category, expected_cat)

        class _MalformedClient:
            def generate_vision_json(self, *_a: object, **_k: object) -> str:
                return "{not valid json"

        det_bad = GeminiDetector(api_key="dummy", client=_MalformedClient())
        self.assertEqual(det_bad.detect(frame, 0), [])
        self.assertEqual(det_bad.last_error_category, "malformed_json")


if __name__ == "__main__":
    unittest.main()
