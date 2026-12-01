# Requirements & Definition-of-Done Traceability Matrix

This matrix maps every functional requirement (`R1`–`R7`), deliverable (`D1`–`D8`), and quality gate (`PSA`, `CQ`, `SEC`, `EFF`, `TST`, `A11Y`, `GS`) to its implementing module(s), test(s), UI view, and verification command.

## Functional Requirements (R1–R7) & Deliverables (D1–D8)

| ID | Requirement / Deliverable | Module Path(s) | Test File(s) | UI View | Verify Command |
|----|---------------------------|----------------|--------------|---------|----------------|
| **R1** | Multimodal, multisource, multi-temporal data fusion | `scripts/fetch_demo_data.py`, `data/demo/`, `backend/app/hazard/raster_io.py`, `backend/app/agents/orchestrator.py` | `backend/tests/integration/test_pipeline_end_to_end.py` | Console, Data & Exports | `pytest backend/tests/integration/test_pipeline_end_to_end.py` |
| **R2** | Detect people, vehicles, buildings, flooded areas; assess damage | `backend/app/perception/detectors/`, `backend/app/hazard/flood.py`, `backend/app/hazard/damage.py` | `backend/tests/unit/perception/`, `backend/tests/unit/hazard/` | Console, Video | `pytest backend/tests/unit/perception backend/tests/unit/hazard` |
| **R3** | Georeference UAV detections from GNSS, pose, gimbal, intrinsics | `backend/app/geo/georef.py`, `backend/app/geo/camera.py`, `backend/app/geo/crs.py` | `backend/tests/unit/geo/` | Console, Video, Accuracy | `pytest backend/tests/unit/geo` |
| **R4** | Nearby facilities, road conditions, accessible routes, cut-off clusters | `backend/app/spatial/network.py`, `backend/app/spatial/access.py`, `backend/app/spatial/facilities.py` | `backend/tests/unit/spatial/` | Console, Plan | `pytest backend/tests/unit/spatial` |
| **R5** | Six specialized agents over shared typed state + immutable trace | `backend/app/agents/orchestrator.py`, `backend/app/agents/state.py`, `backend/app/agents/verifier.py` | `backend/tests/unit/agents/` | Agent Ledger | `pytest backend/tests/unit/agents` |
| **R6** | Risk prioritization with factor bars + explainable resource assignment | `backend/app/planning/scoring.py`, `backend/app/planning/assignment.py`, `backend/app/planning/routing.py` | `backend/tests/unit/planning/` | Console, Plan | `pytest backend/tests/unit/planning` |
| **R7** | Annotated video, map view, GeoJSON & CSV detection records | `backend/app/perception/annotate.py`, `backend/app/perception/captions.py`, `backend/app/export/geojson.py`, `backend/app/export/csv_export.py` | `backend/tests/unit/export/`, `backend/tests/integration/test_api_flows.py` | Console, Video, Data & Exports | `pytest backend/tests/unit/export backend/tests/integration/test_api_flows.py` |
| **D1** | Integrated working prototype (signed-out, degraded mode without key) | `backend/app/main.py`, `backend/app/api/`, `backend/app/static/` | `backend/tests/integration/test_api_flows.py` | All views | `make demo` |
| **D2** | Detection & damage models (ONNX / Gemini / Reference + SAR flood) | `backend/app/perception/detectors/`, `backend/app/hazard/flood.py`, `MODEL_CARD.md` | `backend/tests/unit/perception/`, `backend/tests/unit/hazard/` | Console, Video | `pytest backend/tests/unit/perception backend/tests/unit/hazard` |
| **D3** | Edge-optimized video pipeline + profiles + host benchmarks | `backend/app/edge/pipeline.py`, `backend/app/edge/profile.py`, `backend/app/edge/benchmark.py`, `configs/edge_profiles.yaml` | `backend/tests/unit/perception/` | Data & Exports | `make bench` |
| **D4** | Schema-validated RFC 7946 GeoJSON and CSV exports | `backend/app/export/geojson.py`, `backend/app/export/csv_export.py`, `backend/app/export/schemas/detections.schema.json` | `backend/tests/unit/export/` | Data & Exports | `pytest backend/tests/unit/export` |
| **D5** | Annotated H.264 MP4 + WebVTT captions + vector map view | `backend/app/perception/annotate.py`, `backend/app/perception/captions.py`, `backend/app/static/` | `backend/tests/integration/test_api_flows.py` | Console, Video | `python3 scripts/build_demo_artifacts.py` |
| **D6** | Agentic decision support (damage, access, priority, trace ledger) | `backend/app/agents/`, `backend/app/api/routes_mission.py` | `backend/tests/unit/agents/` | Agent Ledger, Console | `pytest backend/tests/unit/agents` |
| **D7** | Resource planning: depots, routes, ETAs, rationales, constraint checks | `backend/app/planning/`, `backend/app/agents/response_planner.py`, `backend/app/agents/verifier.py` | `backend/tests/unit/planning/`, `backend/tests/unit/agents/` | Plan, `/sitrep` | `pytest backend/tests/unit/planning backend/tests/unit/agents` |
| **D8** | Georeferencing accuracy evaluation vs ≤ 10 m target (Monte Carlo + GCP) | `backend/app/eval/georef_montecarlo.py`, `backend/app/eval/georef_gcp.py`, `backend/app/eval/report.py`, `configs/evaluation.yaml` | `backend/tests/unit/geo/` | Accuracy | `make eval` |

## Definition-of-Done Quality Signals

| Signal | DoD IDs | Evidence Files | Verify Command |
|--------|---------|----------------|----------------|
| **Problem Alignment** | `PSA-1`..`PSA-5` | `docs/PROBLEM_STATEMENT.md`, `docs/TRACEABILITY.md`, `DATA_SOURCES.md`, `docs/GEOREFERENCING.md`, `README.md` | `python3 scripts/check_readme.py` |
| **Code Quality** | `CQ-1`..`CQ-9` | `pyproject.toml`, `backend/app/core/errors.py`, `configs/*.yaml`, `docs/DECISIONS.md`, `docs/CODE_MODULARITY.md`, `Makefile` | `ruff check backend scripts && mypy backend/app` |
| **Security** | `SEC-1`..`SEC-13` | `SECURITY.md`, `backend/app/api/security.py`, `backend/app/core/config.py`, `Procfile`, `deploy/service.yaml`, `.github/workflows/ci.yml` (SEC-12: Cloud Run Buildpacks Python runtime hardening & `/healthz` probes) | `pytest backend/tests/security && bandit -r backend/app -ll` |
| **Efficiency** | `EFF-1`..`EFF-10` | `backend/app/core/cache.py`, `backend/app/geo/georef.py`, `backend/app/hazard/damage.py`, `backend/app/spatial/network.py`, `backend/app/edge/benchmark.py`, `Procfile`, `deploy/cloudrun.sh` (EFF-9: slim Cloud Run Buildpacks Python runtime) | `make bench` |
| **Testing** | `TST-1`..`TST-10` | `TESTING.md`, `backend/tests/unit/`, `backend/tests/integration/`, `backend/tests/security/`, `.github/workflows/ci.yml` | `make test` |
| **Accessibility** | `A11Y-1`..`A11Y-9` | `ACCESSIBILITY.md`, `backend/app/static/styles/tokens.css`, `backend/app/perception/captions.py`, `scripts/check_contrast.py` | `python3 scripts/check_contrast.py` |
| **Google Services** | `GS-1`..`GS-7` | `backend/app/agents/llm.py`, `backend/app/core/config.py`, `backend/app/core/logging.py`, `deploy/cloudrun.sh`, `deploy/service.yaml` | `pytest backend/tests/unit/agents backend/tests/unit/core` |
