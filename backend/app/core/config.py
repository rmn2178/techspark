"""Validated application settings with optional Google Cloud Secret Manager loading.

Inputs/Outputs: Settings instance loaded from environment variables and YAML configs.
Conventions: Secrets are never logged or exposed in serialized config views.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import yaml

from backend.app.core.constants import (
    CONFIGS_DIR,
    DEFAULT_GEMINI_TIMEOUT_S,
    DEFAULT_GEOREF_MAX_RANGE_M,
    DEFAULT_MAX_BODY_BYTES,
    DEFAULT_MAX_CONCURRENT_RUNS,
    DEFAULT_RATE_LIMIT_PER_MIN,
    DEMO_DATA_DIR,
    VALID_BACKENDS,
)
from backend.app.core.logging import get_logger

logger = get_logger(__name__)


class SecretStoreProtocol(Protocol):
    """Protocol for secret retrieval, enabling mocked Secret Manager tests."""

    def get_secret(self, project_id: str, secret_name: str) -> str | None:
        ...


class GcpSecretManagerStore:
    """Google Cloud Secret Manager client wrapper (loaded only when configured)."""

    def get_secret(self, project_id: str, secret_name: str) -> str | None:
        try:
            from google.cloud import secretmanager  # type: ignore[import-not-found]
        except ImportError:
            logger.warning(
                "google-cloud-secret-manager not installed; skipping Secret Manager lookup"
            )
            return None
        client = secretmanager.SecretManagerServiceClient()
        name = f"projects/{project_id}/secrets/{secret_name}/versions/latest"
        response = client.access_secret_version(request={"name": name})
        return str(response.payload.data.decode("utf-8")).strip()


class Settings:
    """Validated runtime settings loaded from environment variables."""

    def __init__(
        self,
        *,
        secret_store: SecretStoreProtocol | None = None,
    ) -> None:
        self.app_env: str = os.getenv("APP_ENV", "development")
        self.log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()
        self.port: int = int(os.getenv("PORT", "8080"))
        self.gcp_project_id: str = os.getenv("GCP_PROJECT_ID", "")
        self.gemini_secret_name: str = os.getenv("GEMINI_SECRET_NAME", "")
        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        self.gemini_timeout_s: float = float(
            os.getenv("GEMINI_TIMEOUT_S", str(DEFAULT_GEMINI_TIMEOUT_S))
        )
        backend = os.getenv("DETECTOR_BACKEND", "reference").lower()
        if backend not in VALID_BACKENDS:
            raise ValueError(f"Invalid DETECTOR_BACKEND: {backend}")
        self.detector_backend: str = backend
        self.model_path: str = os.getenv("MODEL_PATH", "")
        self.rate_limit_per_min: int = max(
            1, int(os.getenv("RATE_LIMIT_PER_MIN", str(DEFAULT_RATE_LIMIT_PER_MIN)))
        )
        self.max_body_bytes: int = max(
            1024, int(os.getenv("MAX_BODY_BYTES", str(DEFAULT_MAX_BODY_BYTES)))
        )
        self.max_concurrent_runs: int = max(
            1, int(os.getenv("MAX_CONCURRENT_RUNS", str(DEFAULT_MAX_CONCURRENT_RUNS)))
        )
        self.frame_stride: int = max(1, int(os.getenv("FRAME_STRIDE", "2")))
        self.georef_max_range_m: float = float(
            os.getenv("GEOREF_MAX_RANGE_M", str(DEFAULT_GEOREF_MAX_RANGE_M))
        )
        self.edge_profile: str = os.getenv("EDGE_PROFILE", "cpu")
        self.demo_data_dir: Path = Path(os.getenv("DEMO_DATA_DIR", str(DEMO_DATA_DIR)))

        # Optionally load Gemini key from Google Cloud Secret Manager
        if not self.gemini_api_key and self.gcp_project_id and self.gemini_secret_name:
            store = secret_store or GcpSecretManagerStore()
            try:
                loaded = store.get_secret(self.gcp_project_id, self.gemini_secret_name)
                if loaded:
                    self.gemini_api_key = loaded
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Secret Manager lookup failed; continuing without Gemini key",
                    extra={"extra_fields": {"error_type": type(exc).__name__}},
                )

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def load_yaml_config(filename: str) -> dict[str, Any]:
    """Load a YAML configuration file from configs/."""
    path = CONFIGS_DIR / filename
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {filename}")
    return data
