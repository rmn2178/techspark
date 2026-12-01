# Edge Pipeline Benchmarks

Measured on the host machine listed below using the simulated demo clip (`data/demo/uav/mission_clip.mp4`).
The `jetson` profile in `configs/edge_profiles.yaml` is **not tested on physical Jetson hardware** (`tested_on_device: false`).

## Host Environment

- **Timestamp (UTC):** `2026-12-01T04:37:01Z`
- **OS / Kernel:** `Linux 6.12.105+`
- **Architecture:** `x86_64`
- **CPU Cores:** `2`
- **Python:** `3.11.2`
- **Profile / Backend:** `cpu` / `reference`
- **Command:** `python3 -m backend.app.edge.benchmark`

## Per-Stage Latency

| Stage | Total (ms) | Mean per frame (ms) |
|-------|-----------:|--------------------:|
| Decode + stride | 19.63 | 1.31 |
| Letterbox | 4.98 | 0.33 |
| Detector inference | 34.90 | 2.33 |
| NMS | 0.07 | 0.00 |
| IoU Tracker | 0.38 | 0.03 |
| Georeferencing | 57.78 | 3.85 |
| JSONL Buffer | 0.72 | 0.05 |
| **Total** | **118.47** | **7.90** |

## Throughput and Memory

- **Frames processed:** `15`
- **Georeferenced detections:** `8`
- **Measured throughput:** `126.61 FPS`
- **Peak RSS memory:** `95.94 MB`
