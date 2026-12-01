# Problem Statement — Agentic AI-Powered Disaster Assessment and Emergency Response System

## Overview

Design and build **Floodline**, an agentic AI-powered disaster assessment and emergency response system that fuses multimodal, multisource, and multi-temporal Earth observation, UAV video/telemetry, and geospatial infrastructure data to detect affected objects, georeference detections accurately, evaluate flood impact and road accessibility, prioritize high-risk zones, and produce explainable emergency response plans.

## Functional Requirements (R1–R7)

- **R1 — Multimodal, Multisource, Multi-Temporal Data Fusion:** Combine pre- and post-event satellite imagery (SAR / optical), UAV imagery/video with telemetry and camera intrinsics, area-of-interest maps, road networks, building footprints, population/occupancy assumptions, critical facilities (hospitals, shelters, clinics, fire/police depots), and available emergency response resources.
- **R2 — Object Detection & Damage Assessment:** Detect people, vehicles, buildings, and affected areas from UAV and satellite data; assess inundation exposure and damage to buildings, roads, and critical infrastructure.
- **R3 — Photogrammetric Georeferencing:** Georeference UAV image detections onto WGS84 ground coordinates using UAV GNSS position, altitude above ground level (AGL), airframe attitude (yaw, pitch, roll), gimbal orientation, and calibrated camera intrinsic parameters (focal length, principal point, lens distortion).
- **R4 — Location & Accessibility Analysis:** Analyze affected locations, nearby critical facilities, flood-blocked road segments, reachable road routes from depots, and isolated (cut-off) clusters requiring boat or air access.
- **R5 — Specialized Multi-Agent Collaboration:** Coordinate specialized agents—Image Interpreter, Damage Analyst, Spatial Reasoner, Prioritiser, Response Planner, and Verifier—over a shared typed state with an auditable execution trace.
- **R6 — Risk Prioritization & Explainable Response Planning:** Score and rank high-risk priority zones with transparent factor contributions and sensitivity notes; generate explainable recommendations assigning response teams, equipment, and routes while respecting unit mobility and capacity constraints.
- **R7 — Visual & Structured Operational Outputs:** Deliver annotated UAV video with HUD and captions, an interactive map visualization of detections/layers/zones/routes, and structured detection records containing object class, bounding box, georeferenced location, and UTC timestamp in GeoJSON and CSV formats.

## Required Deliverables (D1–D8)

- **D1:** Working integrated end-to-end prototype with one-click demo execution (signed-out, usable even without an external LLM key in labelled degraded mode).
- **D2:** Models/backends for object detection and damage/inundation assessment using satellite and UAV data (with documented provenance and licences).
- **D3:** Edge-optimized UAV video inference pipeline structured for embedded GPUs (TensorRT/CUDA/ONNX Runtime profiles), with host benchmarks and honest hardware-testing status.
- **D4:** Georeferenced detection records exported as RFC 7946 GeoJSON and CSV, validated against JSON Schema.
- **D5:** Browser-playable annotated UAV video (H.264 MP4 + WebVTT captions) and an interactive vector map view of detected objects, flood extent, road status, priority zones, and response routes.
- **D6:** Agentic decision-support workflow covering damage analysis, accessibility reasoning, priority scoring, and a verifiable agent execution ledger.
- **D7:** Resource deployment planning with depot-to-zone assignments, shortest-path road or boat/air routes, ETAs, rationales, and deterministic constraint verification.
- **D8:** Quantitative evaluation of georeferencing accuracy against a **target mean positional error of ≤ 10 m**, reporting mean, median, P95, and RMSE across altitude and off-nadir conditions with explicit noise models and ground-control-point (GCP) support.
