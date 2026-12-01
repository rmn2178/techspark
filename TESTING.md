# Testing Strategy & Verification Matrix

## Test Pyramid & Determinism Policy

Floodline enforces a three-tier offline test pyramid (`backend/tests/`):

1. **Unit Tests (`backend/tests/unit/`):** Fast, pure-function and module tests covering `geo/`, `perception/`, `hazard/`, `spatial/`, `planning/`, `agents/`, `export/`, and `core/`. Includes **Hypothesis** property-based round-trip tests for photogrammetric projection and CRS transforms (`TST-2`) and a **sign-convention canary test** (`TST-7`) that fails if any Euler angle sign is flipped.
2. **Integration Tests (`backend/tests/integration/`):** End-to-end mission pipeline (`test_pipeline_end_to_end.py`) and FastAPI HTTP contract tests (`test_api_flows.py`) on tiny deterministic fixtures, including RFC 7946 GeoJSON / CSV JSON-Schema validation and golden-file checks (`TST-3`).
3. **Security Tests (`backend/tests/security/`):** Strict CSP and security headers (`test_headers.py`), rate-limit / body-size / invalid-ID bounds (`test_limits.py`), path traversal rejection (`test_paths.py`), and direct/indirect prompt injection including a malicious OSM facility name (`test_injection.py`).

**Offline & Mocking Policy (`TST-4`):**
- Zero external network calls are permitted during tests.
- Random number generators use fixed seeds (`configs/evaluation.yaml`).
- Google Gemini (`backend/app/agents/llm.py`) and Google Cloud Secret Manager (`backend/app/core/config.py`) sit behind Python `Protocol` interfaces and are replaced with deterministic fakes in tests.

## Commands

```bash
# Run full test suite with coverage report
make test

# Run full CI verification gate (ruff, mypy, >=70% overall & >=80% core coverage, bandit, contrast, readme, hygiene)
make check

# Run targeted suites
pytest backend/tests/unit/geo -v
pytest backend/tests/integration -v
pytest backend/tests/security -v
```

## Requirement to Test Matrix

| Requirement / DoD | Test Location | What It Verifies |
|-------------------|---------------|------------------|
| `R3`, `D8`, `TST-2`, `TST-7` | `backend/tests/unit/geo/` | Nadir/oblique ray projection, Hypothesis project-unproject round trip (< 1e-6 m), distortion round trip, sky/horizon ray rejection, sign-convention canary, Monte Carlo & GCP metrics |
| `R2`, `D2`, `D3`, `D5` | `backend/tests/unit/perception/` | Letterbox/un-letterbox round trip, NMS, tiling merge, IoU tracker, metric spatial deduplication, WebVTT generation, ONNX checksum rejection |
| `R2`, `R4` | `backend/tests/unit/hazard/` | Synthetic SAR flood masks (empty, partial, full flood), STRtree building inundation exposure, blocked-road fraction thresholds |
| `R4` | `backend/tests/unit/spatial/` | Road graph shortest paths with blocked edges removed, nearest facilities, cut-off cluster flagging |
| `R6`, `D7` | `backend/tests/unit/planning/` | Priority zone clustering, factor contributions, weight sensitivity, linear sum assignment under mobility/capacity constraints |
| `R5`, `D6`, `GS-1` | `backend/tests/unit/agents/` | Six-agent orchestrator trace, Gemini structured output & failure fallbacks, Verifier double-assignment/blocked-road/numeric-claim checks |
| `R7`, `D4`, `TST-3` | `backend/tests/unit/export/` | RFC 7946 `[lon, lat]` GeoJSON & CSV JSON-Schema validation, golden-file regression |
| `GS-3`, `GS-4`, `SEC-7` | `backend/tests/unit/core/` | Mocked Secret Manager loading, Cloud Logging JSON format & secret redaction, content-hash caching |
| `R1`, `D1`, `D5` | `backend/tests/integration/` | Full offline demo pipeline, API endpoints (`/healthz`, `/api/v1/runs`, layers, zones, plan, trace, video Range, captions, `/sitrep`) |
| `SEC-1`..`SEC-10` | `backend/tests/security/` | CSP & security headers, no wildcard CORS, 429 rate limits, 413 body limits, invalid IDs, path traversal, prompt injection via malicious facility name |

## Failure-Path Inventory (`TST-5`)

Every required failure path has an explicit deterministic test:

- Gemini API timeout -> labelled `"template"` fallback without crashing or inventing findings.
- Gemini API quota (429) / auth (401/403) / malformed JSON -> handled separately with labelled fallback.
- Missing `GEMINI_API_KEY` -> clean degraded mode with deterministic core + `"template"` rationales.
- Missing ONNX model file or bad SHA-256 checksum -> structured error raised before session load.
- Empty detections frame / zero-flood raster / full-flood raster -> valid empty or all-inundated outputs without division-by-zero.
- No road path (cut-off cluster) -> flagged as isolated and restricted to boat/air mobility.
- Rate limit exceeded -> HTTP `429` with `Retry-After` header.
- Oversized request body -> HTTP `413` with standard error envelope.
- Invalid `run_id` / path traversal attempt -> HTTP `400`/`404` without exposing filesystem paths.

## Coverage Gates (`TST-6`)

Enforced in `Makefile` and `.github/workflows/ci.yml`:
- **Core modules (`geo`, `hazard`, `planning`, `agents`, `export`, `api`):** ≥ 80% coverage.
- **Overall (`backend/app`):** ≥ 70% coverage.
