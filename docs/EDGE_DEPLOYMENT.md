# Edge Deployment Guide (Embedded GPU / ONNX Runtime)

> **Hardware Testing Status: NOT tested on Jetson hardware.**
> The edge video pipeline (`backend/app/edge/pipeline.py`) and execution profiles (`configs/edge_profiles.yaml`) are designed and structured for embedded NVIDIA Jetson GPUs (TensorRT / CUDA Execution Providers via ONNX Runtime), but all benchmarks in `docs/BENCHMARKS.md` were measured on host CPU only. No Jetson FPS or power figures are claimed.

## Pipeline Architecture

`backend/app/edge/pipeline.py` implements a bounded-memory streaming loop:

1. **Frame decode & stride** (`FRAME_STRIDE`, profile `frame_stride`) to drop redundant consecutive UAV frames.
2. **Resolution cap & letterbox** (`max_width_px`, `backend/app/perception/letterbox.py`) preserving aspect ratio with exact inverse box mapping.
3. **Single-session ONNX Runtime inference** (`backend/app/perception/detectors/onnx_detector.py`), selecting providers in priority order from `configs/edge_profiles.yaml` and verifying the model SHA-256 digest before loading.
4. **NMS + IoU tracking + batch NumPy georeferencing** (`nms.py`, `tracker.py`, `georef.py`).
5. **Streaming JSONL emission** so memory stays bounded regardless of flight duration.

## Configured Edge Profiles (`configs/edge_profiles.yaml`)

| Profile | ONNX Execution Providers (Priority Order) | Frame Stride | Max Width | Precision | Tested on Device |
|---------|-------------------------------------------|--------------|-----------|-----------|------------------|
| `cpu` | `CPUExecutionProvider` | 2 | 640 px | FP32 | Yes (host CPU) |
| `jetson` | `TensorrtExecutionProvider`, `CUDAExecutionProvider`, `CPUExecutionProvider` | 1 | 640 px | FP16 | **No (untested)** |

## Running on an Embedded GPU (Reference Steps)

1. Install JetPack and the matching `onnxruntime-gpu` wheel for your Jetson L4T version.
2. Fetch and SHA-256 verify YOLOX-Nano weights:
   ```bash
   python3 scripts/fetch_model.py \
     --url "<YOLOX_NANO_ONNX_HTTPS_URL>" \
     --output models/yolox_nano.onnx
   ```
3. Run with the Jetson profile:
   ```bash
   export DETECTOR_BACKEND=onnx
   export MODEL_PATH=models/yolox_nano.onnx
   export EDGE_PROFILE=jetson
   python3 -m backend.app.edge.benchmark
   ```
4. If TensorRT or CUDA providers are unavailable at runtime, `backend/app/edge/profile.py` automatically falls back to `CPUExecutionProvider` and records the active provider in the run metadata.
