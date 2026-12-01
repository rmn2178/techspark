# Model Card

> **Training Disclosure:** Floodline does **not** claim any custom-trained neural network weights. All ML models listed below are upstream pretrained models (or a deterministic reference CV detector for offline simulated missions), integrated through a typed detector/LLM protocol with explicit provenance tracking.

## 1. Edge Object Detector — YOLOX-Nano (ONNX Runtime)

- **Model:** YOLOX-Nano (`yolox_nano.onnx`, Megvii-BaseDetection)
- **Licence:** Apache-2.0
- **Source:** Official Megvii YOLOX release (`https://github.com/Megvii-BaseDetection/YOLOX`)
- **Weight Distribution:** Not committed to git; fetched and SHA-256 verified via `scripts/fetch_model.py` and `models/checksums.txt`.
- **Input Size & Preprocessing:** 640×640 (or 416×416) RGB letterboxed via `backend/app/perception/letterbox.py`, optional overlapping 320×320 tiling (`tiling.py`) for small aerial targets, followed by class-aware NMS (`nms.py`) with thresholds in `configs/detector.yaml`.
- **Classes Mapped:** COCO `person` -> `person`; COCO `car`/`truck`/`bus`/`motorcycle`/`boat` -> `vehicle`. Flooded areas and building inundation exposure are computed deterministically from satellite SAR masks (`backend/app/hazard/`), not from YOLOX.
- **Known Limitations on Aerial / Flood Imagery:**
  - Pretrained on ground-level COCO photographs; top-down nadir and oblique UAV perspectives reduce recall on small or partially occluded people and vehicles.
  - Water glare, muddy floodwater, and debris can trigger false positives; confidence thresholds (`0.35`) and spatial deduplication (`configs/detector.yaml`) mitigate but do not eliminate errors.
  - Not benchmarked on real disaster UAV imagery in this repository; edge GPU execution is **not tested on Jetson hardware**.

## 2. Multimodal Vision & Rationale Model — Google Gemini (`gemini-2.5-flash`)

- **Model:** Configurable via `GEMINI_MODEL` (default `gemini-2.5-flash`) via the official `google-genai` SDK (`backend/app/agents/llm.py`).
- **Licence / Terms:** Google Gemini API Terms of Service (cloud-hosted API; called server-side only).
- **Intended Use:**
  1. Optional vision backend (`DETECTOR_BACKEND=gemini`) returning schema-validated bounding boxes (clamped and rejected if out of frame).
  2. Natural-language deployment rationale drafting in `backend/app/agents/response_planner.py`.
- **Guardrails & Failure Handling:**
  - Structured JSON output with strict Pydantic schema validation (`extra="forbid"`).
  - Outbound timeout (`GEMINI_TIMEOUT_S`), transient-only retries, token usage logging, and input-hash caching.
  - Deterministic `Verifier` agent (`backend/app/agents/verifier.py`) checks that every numeric figure in a Gemini rationale matches the computed facts payload; on mismatch, quota, auth, or timeout errors, Floodline falls back to a clearly labelled `"template"` rationale without inventing findings.

## 3. Reference CV Detector (`DETECTOR_BACKEND=reference`)

- **Implementation:** `backend/app/perception/detectors/reference_detector.py`
- **Licence:** MIT (part of Floodline)
- **Intended Use:** Deterministic offline detector for the simulated UAV demo mission (`data/demo/uav/mission_clip.mp4`), using colour/contour/template cues on synthetic frames so end-to-end runs, exports, and CI tests execute reliably without network access or large weight files.
- **Limitations:** Designed strictly for the simulated demo scenario; recorded as `backend="reference"` and `provenance="simulated"` in every GeoJSON/CSV record and UI badge.
