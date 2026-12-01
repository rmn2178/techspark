# Floodline — Agentic Disaster Assessment & Emergency Response

Floodline fuses pre/post satellite SAR imagery, UAV video and telemetry, road networks, building footprints, and critical facility maps to detect affected objects, georeference detections in WGS84, evaluate flood exposure and road access, prioritize high-risk zones, and produce verified emergency response plans.

[![CI](https://github.com/floodline/floodline/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml) · **Demo data:** `SIMULATED` (synthetic Adyar Basin, Chennai flood scenario with known ground truth — see `DATA_SOURCES.md`) · **Degraded mode:** works fully offline without a Gemini API key.

## 30-Second Tour

1. Start the server (`make demo`) or open the deployed Cloud Run URL signed-out and click **Run demo mission**.
2. **Console:** Inspect the pure-vector map (flood polygons with hatch, buildings by inundation exposure, open vs. blocked roads, merged detections, and response routes) alongside the ranked **Priority zones** list with per-factor score bars.
3. **Video:** Play the annotated H.264 UAV clip with WebVTT captions (`captions.vtt`); click any detection row to seek the video and sync the map marker.
4. **Agent ledger:** Review the immutable trace of all six agents (`Image Interpreter` → `Damage Analyst` → `Spatial Reasoner` → `Prioritiser` → `Response Planner` → `Verifier`), including which rationales came from `gemini` vs. `template`.
5. **Plan & SITREP:** Inspect depot-to-zone unit assignments, shortest-path routes, ETAs, and Verifier constraint checks; open `/sitrep` for a print-optimised one-page situation report.
6. **Accuracy:** Inspect the Monte Carlo georeferencing error CDF and condition table against the **10 m mean positional error target** (explicitly labelled `SIMULATED`).

## The Problem & Our Approach

During rapid-onset urban flooding, emergency coordinators receive fragmented inputs—pre/post satellite passes, UAV clips, road maps, and facility lists—without a fast way to convert pixel detections into accurate ground coordinates, identify cut-off neighbourhoods, and dispatch limited boat and road teams safely.

Floodline solves this with a strict separation of responsibilities: **deterministic code decides; Gemini interprets and explains; a Verifier checks.** Photogrammetric back-projection, SAR flood masking, `STRtree` exposure intersections, road-graph routing, weighted priority scoring, and optimal unit assignment execute in typed, unit-tested Python modules. Google Gemini (`google-genai`) assists visual interpretation and drafts natural-language rationales, while the deterministic Verifier audits every constraint and numeric claim. Live telemetry ingest, real-time Jetson flight testing, and authenticated multi-tenant ops are deliberately out of scope.

## Requirements Traceability

Full matrix (including all Definition-of-Done IDs) in `docs/TRACEABILITY.md`; problem statement in `docs/PROBLEM_STATEMENT.md`.

| ID | Requirement / Deliverable | Where It Lives | Proof |
|----|---------------------------|----------------|-------|
| **R1** | Multimodal, multisource, multi-temporal data fusion | `data/demo/`, `scripts/fetch_demo_data.py` | `pytest backend/tests/integration` |
| **R2** | Detect people, vehicles, buildings, flood exposure | `backend/app/perception/`, `backend/app/hazard/` | `pytest backend/tests/unit/perception backend/tests/unit/hazard` |
| **R3** | Georeference UAV detections (GNSS, attitude, gimbal, intrinsics) | `backend/app/geo/georef.py`, `backend/app/geo/crs.py` | `pytest backend/tests/unit/geo` |
| **R4** | Nearby facilities, road blocking, accessible routes, cut-off clusters | `backend/app/spatial/` | `pytest backend/tests/unit/spatial` |
| **R5** | Six specialized agents over shared typed state + trace | `backend/app/agents/` | `pytest backend/tests/unit/agents` |
| **R6** | Risk prioritization + explainable resource deployment | `backend/app/planning/` | `pytest backend/tests/unit/planning` |
| **R7** | Annotated video, vector map, GeoJSON & CSV records | `backend/app/export/`, `backend/app/perception/` | `pytest backend/tests/unit/export` |
| **D1–D8** | Integrated prototype, edge pipeline, exports, accuracy eval vs 10 m | `backend/app/`, `configs/`, `deploy/` | `make check`, `make eval`, `make bench` |

## 7-Signal Evidence Map

| Signal | What We Did | Key Files | Verify With |
|--------|-------------|-----------|-------------|
| **Problem Alignment** | Mapped R1–R7 & D1–D8 end-to-end; explicit `SIMULATED` badges, inundation vs. structural naming, 10 m georef evaluation (`PSA-1`..`PSA-5`) | `docs/PROBLEM_STATEMENT.md`, `docs/TRACEABILITY.md`, `DATA_SOURCES.md` | `python3 scripts/check_readme.py` |
| **Code Quality** | `mypy --strict`, `ruff` (complexity ≤ 12), YAML configs, typed protocols, layered modularity, central error taxonomy, ADRs (`CQ-1`..`CQ-9`) | `pyproject.toml`, `configs/`, `backend/app/core/errors.py`, `docs/DECISIONS.md`, `docs/CODE_MODULARITY.md` | `ruff check backend scripts && mypy backend/app` |
| **Security** | Server-side Gemini, Secret Manager, `extra="forbid"`, strict CSP/headers, rate/body/concurrency limits, prompt-injection tests, managed Cloud Run Buildpacks runtime (`SEC-1`..`SEC-13`) | `SECURITY.md`, `backend/app/api/`, `Procfile`, `.github/workflows/ci.yml` | `pytest backend/tests/security && bandit -r backend/app -ll` |
| **Efficiency** | Off-event-loop runs, content-hash caching, vectorized NumPy georef, `STRtree`, cached road graph, source-based Buildpacks deploy, host benchmarks (`EFF-1`..`EFF-10`) | `backend/app/core/cache.py`, `backend/app/geo/georef.py`, `backend/app/edge/` | `make bench` |
| **Testing** | Unit/integration/security pyramid, Hypothesis round-trip tests, sign-convention canary, JSON-Schema & golden tests, TST-5 failure paths, ≥80% core / ≥70% overall gates (`TST-1`..`TST-10`) | `TESTING.md`, `backend/tests/`, `.github/workflows/ci.yml` | `make test` |
| **Accessibility** | WCAG 2.1 AA light/dark tokens, automated contrast gate, keyboard shortcuts, map table equivalents, WebVTT video captions, `aria-live` (`A11Y-1`..`A11Y-9`) | `ACCESSIBILITY.md`, `backend/app/static/styles/tokens.css`, `scripts/check_contrast.py` | `python3 scripts/check_contrast.py` |
| **Google Services** | Gemini API (`google-genai`), Cloud Run (`deploy/`), Secret Manager (`config.py`), Cloud Logging JSON (`logging.py`), all mocked in tests (`GS-1`..`GS-7`) | `backend/app/agents/`, `backend/app/core/config.py`, `backend/app/core/logging.py`, `deploy/` | `pytest backend/tests/unit/agents backend/tests/unit/core` |

## Architecture

Full system diagram, data flow, and stateless content-hash caching details are in `docs/ARCHITECTURE.md`; layered module boundaries, Protocol-based dependency injection, and frontend ES module organization are documented in `docs/CODE_MODULARITY.md`; OpenAPI docs are served at `/docs`.

Six specialized agents execute sequentially over a single typed state, appending immutable entries to `/api/v1/runs/{run_id}/trace`:
1. **Image Interpreter:** UAV frames → detections, IoU tracks, WGS84 georef, deduplication, annotated MP4 + VTT (deterministic CV/ONNX or optional Gemini vision).
2. **Damage Analyst:** Pre/post SAR rasters → flood polygons → `STRtree` building inundation exposure and blocked road segments (deterministic).
3. **Spatial Reasoner:** Road graph minus blocked edges → depot travel times, nearest facilities, cut-off cluster detection (deterministic).
4. **Prioritiser:** Grid clustering → weighted priority score (`configs/scoring.yaml`), factor contributions, sensitivity note (deterministic).
5. **Response Planner:** Mobility/capacity-constrained linear assignment + routes + ETAs (deterministic) with natural-language rationales (Gemini-assisted, labelled `"template"` fallback).
6. **Verifier:** Re-checks double assignment, blocked-road avoidance, capacity, ETAs, and numeric claim fidelity against computed facts (deterministic).

## Georeferencing & Accuracy

Photogrammetric conventions (camera/body/NED frames, intrinsic Z-Y-X Euler signs, back-projection equations, WGS84 datum, and `pyproj` metric tangent plane) are documented in `docs/GEOREFERENCING.md`.

Accuracy against the **10 m mean positional error target** is evaluated by `make eval` across a 3×3 simulated grid (`altitudes_agl_m: [60, 100, 120]`, `off_nadir_deg: [0, 20, 40]`, 1,000 trials per condition, fixed seed `20251201`, noise model in `configs/evaluation.yaml`), and real-world GCP evaluation is supported via `backend/app/eval/`.

- **Measured Evaluation Report:** Run `make eval` to generate and inspect `docs/EVALUATION_REPORT.md` (all conditions—including any oblique/high-altitude condition exceeding 10 m—are reported transparently and labelled `SIMULATED`).
- **Measured Pipeline Benchmarks:** Run `make bench` to measure per-stage latency, FPS, and memory on the current host and write `docs/BENCHMARKS.md`.

## Data & Provenance

Every demo asset in `data/demo/` is synthetically generated by `scripts/fetch_demo_data.py` under `CC0-1.0` and tagged `provenance="simulated"`. See `DATA_SOURCES.md` for the complete table and attribution instructions (OpenStreetMap ODbL, Copernicus Sentinel) when swapping in real disaster datasets.

## Google Services

| Service | What It Does Here | File |
|---------|-------------------|------|
| **Gemini API (`google-genai`)** | Server-side visual interpretation (optional backend) and deployment rationale drafting with structured schemas, timeouts, token logging, and labelled fallback | `backend/app/agents/` |
| **Google Cloud Run** | Stateless, public, signed-out service deployed directly from source via Buildpacks (`Procfile`) with `/healthz` probes, 2 vCPU / 2 GiB memory, concurrency 40, auto-scaling 0–4 | `Procfile`, `deploy/cloudrun.sh`, `deploy/service.yaml` |
| **Google Cloud Secret Manager** | Loads `GEMINI_API_KEY` at startup when `GCP_PROJECT_ID` and `GEMINI_SECRET_NAME` are set; never committed or baked into build artifacts | `backend/app/core/config.py`, `deploy/README.md` |
| **Google Cloud Logging** | Structured JSON logs with `severity`, `request_id`, and secret redaction | `backend/app/core/logging.py` |

## Run It

Prerequisites: Python 3.11+ (3.12 recommended for Cloud Run Buildpacks and CI) and `make`.

```bash
make setup     # install pinned runtime + dev dependencies and generate data/demo/
make check     # ruff, mypy strict, pytest coverage gates (>=70% / >=80%), bandit, contrast, readme, hygiene
make test      # run pytest suite with term-missing coverage
make eval      # run Monte Carlo georeferencing evaluation against the 10 m target
make bench     # measure per-stage edge pipeline latency on this host
make demo      # verify offline demo artifacts and start uvicorn on :8080
```

Direct `uvicorn` run & Cloud Run source deploy (Buildpacks via `Procfile`):
```bash
make build                                                 # compile bytecode & verify runtime/static assets
uvicorn backend.app.main:app --host 0.0.0.0 --port 8080    # run locally directly via uvicorn
bash deploy/cloudrun.sh                                    # deploy directly from source to Cloud Run
```
See `deploy/README.md` for IAM, Secret Manager, and `make deploy` instructions.

## API

Interactive OpenAPI documentation is available at `/docs`.

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `GET` | `/healthz` | Liveness probe (no secrets, no external calls) |
| `GET` | `/api/v1/mission` | Demo mission metadata, provenance, timestamps |
| `POST` | `/api/v1/runs` | Start or fetch content-hashed mission run (`run_id`) |
| `GET` | `/api/v1/runs/{run_id}` | Run status and per-stage progress |
| `GET` | `/api/v1/runs/{run_id}/detections.geojson` | RFC 7946 GeoJSON detections (also `.csv`) |
| `GET` | `/api/v1/runs/{run_id}/layers` | Flood polygons, building exposure, road status |
| `GET` | `/api/v1/runs/{run_id}/zones` | Ranked priority zones and factor contributions |
| `GET` | `/api/v1/runs/{run_id}/plan` | Assignments, routes, ETAs, rationales, constraint checks |
| `GET` | `/api/v1/runs/{run_id}/trace` | Immutable 6-agent execution ledger |
| `GET` | `/api/v1/runs/{run_id}/video.mp4` | Annotated H.264 UAV video (supports HTTP `Range`) |
| `GET` | `/api/v1/runs/{run_id}/captions.vtt` | WebVTT detection caption track |
| `GET` / `POST` | `/api/v1/evaluation/georef` | Cached or bounded-parameter georeferencing evaluation |
| `GET` | `/sitrep` | Print-optimised one-page situation report |

## Security

- Secrets loaded exclusively via environment variables or Google Cloud Secret Manager; `.env` is gitignored and CI runs Gitleaks across full git history.
- Strict CSP (`default-src 'self'`), `X-Content-Type-Options: nosniff`, `HSTS`, `COOP/CORP`, and same-origin static serving (no wildcard CORS).
- All inputs validated with Pydantic `extra="forbid"`, regex-checked IDs, body-size limits, rate limits (`429`), and bounded run concurrency.
- Prompt injection defences: untrusted map/facility strings are delimited, Gemini outputs are schema-validated and never rendered as raw HTML, and the deterministic Verifier guards all assignments.
- ONNX weights require SHA-256 verification (`scripts/fetch_model.py`, `models/checksums.txt`); Cloud Run deploys directly from source via managed Buildpacks (`Procfile`) with `/healthz` probes. Full threat matrix in `SECURITY.md`.

## Accessibility

- WCAG 2.1 AA light ("survey paper") and dark ("night ops") design tokens verified by `scripts/check_contrast.py` (≥ 4.5:1 text, ≥ 3.0:1 UI/graphics).
- Severity and object classes never rely on colour alone (distinct shapes, hatching, ink outlines, and text labels).
- Every map entity is mirrored in keyboard-accessible tables/lists; annotated video includes WebVTT captions and a synced table; `aria-live` announces status changes.
- Full checklist, keyboard map (`J`/`K`, `Space`, `[`/`]`, `?`), and honest manual test log in `ACCESSIBILITY.md`.

## Honest Limitations

- **Simulated Demo Data:** All assets in `data/demo/` are synthetically generated (`SIMULATED`) with known ground truth; no real disaster imagery is claimed.
- **Embedded GPU Untested:** The edge pipeline (`backend/app/edge/`, `docs/EDGE_DEPLOYMENT.md`) is structured for TensorRT/CUDA on NVIDIA Jetson but has **not** been tested on Jetson hardware.
- **Inundation Exposure vs. Structural Damage:** Satellite flood-footprint overlap measures *inundation exposure*, not structural engineering damage; any imagery-derived structural assessment is labelled AI-assessed with confidence.
- **Models & Assumptions:** Floodline does not claim custom model training (`MODEL_CARD.md`). Occupancy figures in `data/demo/assumptions.json` and unit inventories in `data/demo/resources.json` are explicit, editable planning assumptions.

## Licence & Attributions

Released under the **MIT License** (`LICENSE`). Model licences (YOLOX-Nano Apache-2.0) are documented in `MODEL_CARD.md`; dataset licences (`CC0-1.0` synthetic demo, plus ODbL / Copernicus Sentinel attribution rules for real data) are documented in `DATA_SOURCES.md`.
