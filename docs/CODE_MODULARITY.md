# Code Modularity & Dependency Boundaries

Floodline is organized around strict unidirectional package layers, structural Protocol interfaces for external dependencies, focused single-responsibility modules, and a modular same-origin frontend. This structure keeps deterministic disaster calculations testable in isolation, prevents circular imports, and lets backends (detectors, elevation models, LLM clients, secret stores) be swapped without editing domain logic.

See [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) for the end-to-end 6-agent pipeline and runtime system diagram.

## 1. Layered Module Architecture

```
Layer 5: api/          FastAPI routers, strict Pydantic schemas, security & rate-limit middleware
            │
            ▼
Layer 4: export/       RFC 7946 GeoJSON, CSV, JSON-Schema validation, print-ready SITREP HTML
            │
            ▼
Layer 3: agents/       6-agent sequential orchestrator, shared MissionState, Verifier, LLM wrapper
            │
            ▼
Layer 2: Domain Engines (sibling packages — pure deterministic computation)
         ├── geo/          Camera intrinsics, CRS transforms, DEM interface, ray-ground georef
         ├── hazard/       SAR raster I/O, flood masking, STRtree building/road exposure
         ├── spatial/      Road graph construction, flood-blocked edge removal, depot & facility access
         ├── planning/     Zone clustering, weighted scoring, linear assignment, routing, resources
         ├── perception/   Video I/O, detectors, letterboxing, tiling, NMS, IoU tracker, dedupe, captions
         ├── edge/         Edge profiles, stage-instrumented pipeline, host benchmarks
         └── eval/         Monte Carlo georeferencing error simulator, GCP evaluator, report writer
            │
            ▼
Layer 1: core/         Config & Secret Manager loading, content-hash cache, error taxonomy, JSON logging, constants
```

### Unidirectional Dependency Rules

Imports flow strictly downward (`api` → `export` → `agents` → domain engines → `core`):

| Layer | May Import | Must NOT Import |
|-------|------------|-----------------|
| `backend/app/core/` | Python stdlib, Pydantic, Google Cloud Secret Manager (optional) | Any domain engine, `agents/`, `export/`, or `api/` |
| Domain engines (`geo/`, `hazard/`, `spatial/`, `planning/`, `perception/`, `edge/`, `eval/`) | `core/`, scientific/geospatial libs (`numpy`, `scipy`, `shapely`, `pyproj`, `networkx`), and narrow read-only types from lower peer math packages (e.g., `eval/` → `geo/`, `perception/` → `geo/`) | `agents/`, `export/`, `api/`, or FastAPI HTTP primitives |
| `backend/app/agents/` | `core/` and domain engines (`geo/`, `hazard/`, `spatial/`, `planning/`, `perception/`) | `api/` (routers, request/response objects) or `export/` |
| `backend/app/export/` | `core/` and typed outputs from `agents/` / domain engines | `api/` |
| `backend/app/api/` & `backend/app/main.py` | `core/`, `agents/`, `export/`, `eval/` | Directly re-implementing domain math or mutating agent internals |

Because domain engines never import FastAPI or HTTP state, every calculation (photogrammetry, SAR flood masking, `STRtree` exposure, road-graph routing, priority scoring, and unit assignment) can be invoked from unit tests, CLI benchmarks (`make bench`), evaluation scripts (`make eval`), or edge runners without booting an HTTP server.

## 2. Protocol-Based Dependency Injection

External services, ML runtimes, and pluggable terrain models are isolated behind Python `typing.Protocol` interfaces so production adapters and deterministic test doubles share the exact same static contract (verified by `mypy --strict`):

| Protocol | Module | Production Implementations | Test / Degraded Implementations |
|----------|--------|----------------------------|---------------------------------|
| `DetectorProtocol` | `backend/app/perception/detectors/base.py` | `OnnxDetector` (`onnx_detector.py`), `GeminiDetector` (`gemini_detector.py`) | `ReferenceDetector` (`reference_detector.py`) for offline/deterministic demo & unit tests |
| `LLMClientProtocol` | `backend/app/agents/llm.py` | `GoogleGenAIClient` (server-side `google-genai` SDK with timeouts & schema validation) | Mock/stub clients in `backend/tests/unit/agents/` and `backend/tests/security/`; graceful `"template"` fallback when no API key is configured |
| `SecretStoreProtocol` | `backend/app/core/config.py` | Google Cloud Secret Manager client (`secretmanager.SecretManagerServiceClient`) | In-memory fake secret store in `backend/tests/unit/core/` and local `.env` fallback |
| `ElevationModel` | `backend/app/geo/dem.py` | Flat-plane or gridded DEM elevation providers for ray-ground intersection | Deterministic constant-elevation and synthetic-terrain stubs in `backend/tests/unit/geo/` |

**Injection conventions:**
- Constructors and orchestration helpers accept Protocol-typed optional parameters (e.g., `detector: DetectorProtocol | None = None`, `llm_client: LLMClientProtocol | None = None`, `secret_store: SecretStoreProtocol | None = None`, `dem: ElevationModel | None = None`).
- Default concrete implementations are wired only at the application boundary (`backend/app/main.py`, `backend/app/agents/orchestrator.py`, or config factory helpers), never hardcoded inside deep domain functions.

## 3. Single-Responsibility File Sizing Discipline

Floodline enforces small, cohesive modules so reviewers and automated tools can reason about each file without cross-cutting sprawl:

- **One responsibility per file:** Each module owns a single concept (e.g., `geo/camera.py` for intrinsics/extrinsics, `geo/crs.py` for WGS84/ENU projections, `geo/georef.py` for ray-ground projection; `api/routes_health.py`, `api/routes_mission.py`, `api/routes_exports.py`, `api/routes_eval.py` for distinct HTTP resource groups).
- **Target size:** Production Python modules stay compact (typically 100–350 lines). When a module grows beyond a single responsibility—such as separating security headers/limits from routing or splitting detector backends into `detectors/`—logic is extracted into dedicated sibling modules.
- **Automated static guardrails (`pyproject.toml` & `Makefile`):**
  - `ruff check backend scripts` enforces McCabe cyclomatic complexity (`≤ 12`), import ordering, unused-import hygiene, and Python 3.11+ idioms.
  - `mypy backend/app` enforces strict static typing across every package and Protocol boundary.
  - `pytest` enforces ≥ 70% overall coverage and ≥ 80% coverage across core packages (`geo`, `hazard`, `planning`, `agents`, `export`, `api`).

## 4. Frontend ES Module Split

The same-origin browser UI served from `backend/app/static/` avoids monolithic scripts and inline event handlers (enforced by strict CSP `script-src 'self'`) by splitting responsibilities across ES modules and layered stylesheets:

- **Application shell & state coordinator (`backend/app/static/app.js`):** Bootstraps the application, manages mission/run state, wires view tabs (Console, Video, Agent Ledger, Plan, Accuracy), handles keyboard shortcuts, and delegates specialized rendering to submodules.
- **Focused UI submodules (`backend/app/static/js/*`):** Feature-scoped ES modules (state/API helpers, view renderers, table/ledger/plan/video sync controllers, and accessibility announcements) imported cleanly without global namespace pollution.
- **Vector map engine (`backend/app/static/map.js`):** Dedicated pure-vector canvas/SVG map renderer for flood polygons with accessible hatching, building inundation footprints, open vs. blocked roads, merged detections, and response routes.
- **Analytical charts (`backend/app/static/charts.js`):** Dedicated renderer for the Monte Carlo georeferencing error CDF, condition comparison visuals, and priority factor contribution bars.
- **Layered stylesheets (`backend/app/static/styles/`):**
  - `tokens.css` — WCAG 2.1 AA light ("survey paper") and dark ("night ops") color/spacing/typography custom properties (verified by `scripts/check_contrast.py`).
  - `base.css` — Reset, typography, and focus-visible defaults.
  - `layout.css` — Responsive grid and panel geometry.
  - `components.css` — Cards, badges, tables, tabs, and factor bars.
  - `print.css` — Print-optimised rules for the one-page `/sitrep` situation report.
