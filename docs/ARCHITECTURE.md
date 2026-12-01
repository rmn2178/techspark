# Floodline System Architecture

## Design Principle

**Deterministic code decides; Gemini interprets and explains; a verifier checks.**

Every operational calculation—photogrammetric ray-ground intersection, SAR flood masking, building inundation overlap, road-graph shortest paths, priority scoring, and optimal resource assignment—runs in deterministic, unit-tested Python modules. Google Gemini (`google-genai`) is invoked server-side only to assist visual scene interpretation and draft human-readable deployment rationales, both constrained by strict schemas and audited by a deterministic Verifier agent.

For package layering, unidirectional dependency boundaries, Protocol-based dependency injection, and frontend ES module organization, see [`docs/CODE_MODULARITY.md`](CODE_MODULARITY.md).

## System Diagram

```
+-----------------------------------------------------------------------------+
|                    Browser (Same-Origin Static UI, No CORS)                 |
|  Console (Vector Map) | Video + VTT | Agent Ledger | Plan | Accuracy | /sitrep
+--------------------------------------+--------------------------------------+
                                       | HTTPS (Strict CSP, Gzip, HTTP Range)
                                       v
+-----------------------------------------------------------------------------+
|                    FastAPI Service (backend/app/main.py)                    |
|  Security Headers | Rate Limit | Body Limit | Concurrency Semaphore | /docs |
+--+-------------------+-----------------------+---------------------------+--+
   |                   |                       |                           |
   | /healthz          | /api/v1/runs          | /api/v1/evaluation/georef |
   v                   v                       v                           v
Liveness     +-------------------+    +------------------+       +-------------------+
Probe        | Content-Hash      |    | Georef Evaluator |       | Cloud Logging     |
             | Artifact Cache    |    | Monte Carlo / GCP|       | JSON + Secret Mgr |
             +---------+---------+    +------------------+       +-------------------+
                       | (cache miss -> worker thread)
                       v
+-----------------------------------------------------------------------------+
|              6-Agent Mission Orchestrator (Shared Typed State)              |
|                                                                             |
|  [1] Image Interpreter  --->  [2] Damage Analyst  --->  [3] Spatial Reasoner|
|      (UAV frames -> dets       (SAR before/after ->      (Road graph ->     |
|       -> track -> georef        flood polygons ->         blocked edges ->  |
|       -> dedupe -> MP4/VTT)     STRtree exposure)         depot access)     |
|                                                                             |
|  [4] Prioritiser        --->  [5] Response Planner ---> [6] Verifier        |
|      (Grid cluster ->          (Linear sum assignment    (Double-assign,    |
|       weighted score ->         + shortest path + ETA     capacity, blocked |
|       factor bars)              + Gemini rationale)       road, fact check) |
+--------------------------------------+--------------------------------------+
                                       |
                                       v
          GeoJSON (RFC 7946) | CSV | Annotated MP4 | WebVTT | Agent Trace
```

## Six-Agent Pipeline & Typed State Model

All agents operate sequentially over a single typed `MissionState` (`backend/app/agents/state.py`), appending an immutable `AgentTraceEntry` (agent name, tools invoked, input/output summary, duration in milliseconds, status, provenance/mode, and verifier outcome) served at `GET /api/v1/runs/{run_id}/trace`:

1. **Image Interpreter (`backend/app/agents/image_interpreter.py`):** Decodes UAV video with configured frame stride, runs the selected detector backend (`reference`, `onnx`, or `gemini`), applies IoU tracking, projects detections to WGS84 via `backend/app/geo/georef.py`, spatially deduplicates across frames, and generates annotated H.264 MP4 + WebVTT captions.
2. **Damage Analyst (`backend/app/agents/damage_analyst.py`):** Loads pre/post SAR rasters (`backend/app/hazard/raster_io.py`), computes the flood mask (`flood.py`), and intersects flood polygons with building footprints and road segments using a Shapely `STRtree` (`damage.py`) to assign inundation exposure severities (`none`, `minor`, `major`, `inundated`) and blocked-road flags.
3. **Spatial Reasoner (`backend/app/agents/spatial_reasoner.py`):** Builds a weighted road graph (`backend/app/spatial/network.py`), removes flood-blocked edges, runs multi-source shortest-path analysis from response depots (`access.py`), computes nearest critical facilities (`facilities.py`), and flags cut-off clusters requiring boat or air mobility.
4. **Prioritiser (`backend/app/agents/prioritiser.py`):** Clusters exposed buildings and merged detections into operational zones (`backend/app/planning/scoring.py`), computes normalized weighted scores from `configs/scoring.yaml`, records per-factor contributions, and evaluates rank sensitivity to weight perturbations.
5. **Response Planner (`backend/app/agents/response_planner.py`):** Solves unit-to-zone allocation (`backend/app/planning/assignment.py`, SciPy `linear_sum_assignment`) subject to mobility (`road`/`boat`/`air`) and capacity constraints, computes routes and ETAs (`routing.py`), and requests natural-language rationales from Gemini (`llm.py`)—falling back cleanly to labelled `"template"` rationales when no key is configured or on transient/quota errors.
6. **Verifier (`backend/app/agents/verifier.py`):** Independently re-checks every assignment: no unit double-assigned, no road unit routed across a blocked edge, capacity bounds respected, ETAs recomputed, and every numeric figure cited in a Gemini rationale verified against the deterministic facts payload. Failed rationales retry at most twice before falling back to a verified `"template"` rationale.

## Stateless Content-Hash Caching

`run_id` is derived as a deterministic SHA-256 content hash of the mission inputs and active YAML configuration (`backend/app/core/cache.py`). On a cache hit, the instance serves the existing result immediately; on a cache miss (e.g., a cold Cloud Run instance), the pipeline deterministically recomputes the identical `run_id` and artifacts. This eliminates sticky sessions and shared-disk dependencies across Cloud Run replicas.

## Interactive API Documentation

OpenAPI documentation is enabled at [`/docs`](/docs) when the server is running (see the endpoint table in `README.md`).
