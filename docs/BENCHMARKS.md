# Edge Pipeline Benchmarks

Measured on the host machine listed below using the simulated demo clip (`data/demo/uav/mission_clip.mp4`).
The `jetson` profile in `configs/edge_profiles.yaml` is **not tested on physical Jetson hardware** (`tested_on_device: false`).

## Host Environment

- **Timestamp (UTC):** `2026-12-01T04:44:41Z`
- **OS / Kernel:** `Linux 6.12.105+`
- **Architecture:** `x86_64`
- **CPU Cores:** `2`
- **Python:** `3.11.2`
- **Profile / Backend:** `cpu` / `reference`
- **Command:** `python3 -m backend.app.edge.benchmark`

## Per-Stage Latency

| Stage | Total (ms) | Mean per frame (ms) |
|-------|-----------:|--------------------:|
| Decode + stride | 22.17 | 1.48 |
| Letterbox | 5.35 | 0.36 |
| Detector inference | 36.87 | 2.46 |
| NMS | 0.07 | 0.00 |
| IoU Tracker | 0.38 | 0.03 |
| Georeferencing | 58.18 | 3.88 |
| JSONL Buffer | 0.65 | 0.04 |
| **Total** | **123.67** | **8.24** |

## Throughput and Memory

- **Frames processed:** `15`
- **Georeferenced detections:** `8`
- **Measured throughput:** `121.29 FPS`
- **Peak RSS memory:** `95.67 MB`
