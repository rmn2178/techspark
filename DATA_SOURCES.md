# Data Sources & Provenance

All demonstration datasets in `data/demo/` are **synthetically generated (`provenance: "simulated"`)** for a flood scenario centred on the Adyar Basin sector (`13.005° N, 80.245° E`), Chennai, with known ground truth for reproducible offline testing and georeferencing accuracy evaluation. Every UI view displaying this data shows an explicit **SIMULATED** badge.

## Demo Dataset Inventory

| Dataset | Path | Provenance | Licence | Attribution | How Produced |
|---------|------|------------|---------|-------------|--------------|
| Area of Interest | `data/demo/aoi.geojson` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| Road Network | `data/demo/roads.geojson` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| Building Footprints | `data/demo/buildings.geojson` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| Critical Facilities | `data/demo/facilities.geojson` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| Response Resources | `data/demo/resources.json` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` (labelled sample inventory) |
| Population Assumptions | `data/demo/assumptions.json` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` (editable occupancy assumptions; not census facts) |
| Pre-Event SAR Raster | `data/demo/satellite/before.npz` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` (160×160, 5 m/px, VV dB) |
| Post-Event SAR Raster | `data/demo/satellite/after.npz` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` (160×160, 5 m/px, VV dB) |
| Satellite Metadata | `data/demo/satellite/metadata.json` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| UAV Camera Intrinsics | `data/demo/uav/camera.json` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| UAV Telemetry | `data/demo/uav/telemetry.csv` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` |
| UAV Ground Truth | `data/demo/uav/ground_truth.json` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` (used by evaluation only) |
| UAV Mission Video | `data/demo/uav/mission_clip.mp4` | `simulated` | `CC0-1.0` (synthetic) | Floodline Demo Generator | `scripts/fetch_demo_data.py` (H.264 MP4) |

## Swapping in Real Open Data

When deploying Floodline on real disaster events, replace `data/demo/` with real datasets and update `provenance` to `"real"` while preserving upstream licences and attribution:

- **Vector maps (roads, buildings, facilities):** OpenStreetMap data is licensed under the **Open Database License (ODbL 1.0)** (`© OpenStreetMap contributors`). Retain ODbL attribution in the UI and SITREP.
- **Pre/post SAR or optical satellite imagery:** **Copernicus Sentinel-1 / Sentinel-2** data is open under the Copernicus Data Policy (`Contains modified Copernicus Sentinel data [year]`).
- **UAV footage & telemetry:** Ensure flight logs use WGS84 (`EPSG:4326`) with verified camera calibration (`camera.json`) and evaluate positional accuracy on surveyed ground control points via `backend/app/eval/georef_gcp.py`.
