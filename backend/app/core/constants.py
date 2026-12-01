"""Application-wide constants with explicit unit suffixes.

Conventions: _m (metres), _deg (degrees), _s (seconds), _px (pixels), _db (decibels).
"""

from __future__ import annotations

from pathlib import Path

APP_NAME = "Floodline"
APP_VERSION = "1.0.0"

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIGS_DIR = REPO_ROOT / "configs"
DEMO_DATA_DIR = REPO_ROOT / "data" / "demo"
MODELS_DIR = REPO_ROOT / "models"
DOCS_DIR = REPO_ROOT / "docs"

# Georeferencing constants
EARTH_RADIUS_M = 6378137.0
MIN_DOWN_RAY_COMPONENT = 1e-3
DEFAULT_GEOREF_MAX_RANGE_M = 2000.0
TARGET_MEAN_ERROR_M = 10.0

# API & Security constants
RUN_ID_REGEX = r"^[a-f0-9]{12,64}$"
DEFAULT_RATE_LIMIT_PER_MIN = 60
DEFAULT_MAX_BODY_BYTES = 1_048_576  # 1 MiB
DEFAULT_MAX_CONCURRENT_RUNS = 2
DEFAULT_GEMINI_TIMEOUT_S = 20.0
MAX_LLM_RETRIES = 2

# Allowed detector backends
VALID_BACKENDS = frozenset({"onnx", "gemini", "reference"})
VALID_PROVENANCE = frozenset({"real", "simulated"})
