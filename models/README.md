# Model Weights & Verification

Floodline does **not** commit binary model weights (`*.onnx`, `*.pt`, `*.pth`) to git. Keeping weights out of version control preserves a small repository footprint (< 10 MB), avoids Git LFS friction, and enforces cryptographic integrity checks at procurement time.

## Supported Edge Model: YOLOX-Nano (Apache-2.0)

- **Architecture:** YOLOX-Nano (`yolox_nano.onnx`), 416×416 or 640×640 input, COCO 80-class pretrained weights mapped to Floodline's `person` and `vehicle` classes (see `configs/detector.yaml` and `MODEL_CARD.md`).
- **Licence:** Apache-2.0 (selected over AGPL-3.0 detectors to avoid copyleft compatibility issues; see `docs/DECISIONS.md`).
- **Runtime:** ONNX Runtime (`backend/app/perception/detectors/onnx_detector.py`), loaded once per process and reused across requests.

## Fetching and Verifying Weights

1. Record the expected SHA-256 digest of the target ONNX file in `models/checksums.txt`.
2. Download and verify weights with `scripts/fetch_model.py`:

```bash
python3 scripts/fetch_model.py \
  --url "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_nano.onnx" \
  --output models/yolox_nano.onnx
```

`scripts/fetch_model.py` downloads to a temporary file, computes the SHA-256 digest, compares it against `models/checksums.txt` (or `--sha256`), and refuses to save the file on mismatch.

At runtime, `onnx_detector.py` also verifies the SHA-256 checksum of `MODEL_PATH` before initializing an `onnxruntime.InferenceSession` (SEC-9). If the model file is missing or fails checksum verification, the detector raises a structured error rather than loading unverified weights.

## Offline / Demo Operation

When `DETECTOR_BACKEND=reference` (the default for the simulated demo mission), Floodline uses the deterministic `reference_detector` on the simulated UAV frames so the entire pipeline and test suite run offline without downloading weights.
