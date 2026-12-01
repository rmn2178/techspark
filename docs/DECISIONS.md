# Architecture Decision Records (ADRs)

## ADR-01: Deterministic Core + LLM Interpreter/Explainer + Verifier

- **Context:** Disaster response requires reproducible geometry, constraint-safe routing, and explainable prioritization. Purely generative LLM agents can hallucinate coordinates, double-assign rescue units, or be steered by prompt injection in map labels.
- **Decision:** Keep all photogrammetry, flood masking, spatial indexing, scoring, and linear-assignment optimization in deterministic Python modules. Restrict Google Gemini (`google-genai`) to visual interpretation (optional backend) and natural-language rationale generation, audited by a deterministic `Verifier` agent that checks every constraint and numeric claim.
- **Consequences:** The application remains 100% functional and auditable in offline/degraded mode without an API key, prompt injection in facility names cannot alter assignments, and every UI rationale is explicitly labelled `"gemini"` or `"template"`.

## ADR-02: ONNX Runtime with Apache-2.0 YOLOX-Nano over AGPL Detectors

- **Context:** Many popular YOLO implementations are distributed under AGPL-3.0, creating licensing conflicts for a permissive MIT-licensed public repository and network-served web application.
- **Decision:** Standardize the edge detector interface on ONNX Runtime (`backend/app/perception/detectors/onnx_detector.py`) targeting **YOLOX-Nano** (Apache-2.0), with SHA-256 checksum verification (`models/checksums.txt`, `scripts/fetch_model.py`) and a deterministic `reference` backend for the offline simulated demo.
- **Consequences:** Clean Apache-2.0 / MIT licence compatibility, zero model weights committed to git, and seamless switching between CPU and TensorRT/CUDA execution providers via `configs/edge_profiles.yaml`.

## ADR-03: Pure-Vector Map Without External Tile Servers

- **Context:** External raster tile servers introduce third-party network dependencies, API keys, CSP relaxations (`img-src`), latency, and broken offline demos.
- **Decision:** Render all map layers (AOI, road network by open/blocked status, building footprints by inundation exposure, flood polygons with hatch pattern, georeferenced detections, critical facilities, and response routes) as self-hosted vector geometry over a survey-sheet canvas.
- **Consequences:** Works completely offline, preserves a strict `default-src 'self'` Content-Security-Policy, and guarantees colour-blind-safe contrast and print fidelity for `/sitrep`.

## ADR-04: Metric CRS via `pyproj` Local Tangent Plane

- **Context:** Computing distances, buffers, or positional errors in raw WGS84 degrees introduces latitude-dependent distortion and subtle bugs.
- **Decision:** Project all metric calculations—georeferencing ground offsets, spatial deduplication radii, Monte Carlo / GCP error evaluation, and road/building intersections—in a local metric Azimuthal Equidistant tangent plane (`backend/app/geo/crs.py` via `pyproj`), while exporting external GeoJSON strictly in RFC 7946 `[lon, lat]` WGS84 order.
- **Consequences:** Sub-millimetre projection round-trip accuracy across operational AOIs and unambiguous unit suffixes (`_m`, `_deg`, `_px`, `_s`).

## ADR-05: Same-Origin FastAPI Static Mount (Zero CORS)

- **Context:** Splitting frontend and backend across origins requires CORS headers, complicates Cloud Run deployment, and increases misconfiguration risk (`Access-Control-Allow-Origin: *`).
- **Decision:** Serve the frontend assets directly from FastAPI (`backend/app/main.py`) on the same origin as `/api/v1/*`, with strict security headers (`CSP`, `X-Content-Type-Options`, `COOP/CORP`, `HSTS`) applied via centralized middleware.
- **Consequences:** Single container image, single Cloud Run URL, zero CORS attack surface, and straightforward signed-out access.
