"""Central error taxonomy and FastAPI exception handler for Floodline.

Inputs/Outputs: Typed FloodlineError hierarchy mapped to {error: {code, message, request_id}}.
Conventions: Generic user-facing messages; internal details logged with redaction only.
"""

from __future__ import annotations

from typing import Any


class FloodlineError(Exception):
    """Base application error with HTTP status and machine-readable code."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(FloodlineError):
    status_code = 422
    code = "VALIDATION_ERROR"


class NotFoundError(FloodlineError):
    status_code = 404
    code = "NOT_FOUND"


class RateLimitError(FloodlineError):
    status_code = 429
    code = "RATE_LIMIT_EXCEEDED"


class PayloadTooLargeError(FloodlineError):
    status_code = 413
    code = "PAYLOAD_TOO_LARGE"


class ExternalServiceError(FloodlineError):
    status_code = 502
    code = "EXTERNAL_SERVICE_ERROR"


class ModelIntegrityError(FloodlineError):
    status_code = 500
    code = "MODEL_INTEGRITY_ERROR"


class GeorefError(FloodlineError):
    status_code = 400
    code = "GEOREF_ERROR"


def error_envelope(code: str, message: str, request_id: str) -> dict[str, Any]:
    """Build standard API error envelope without leaking stack traces."""
    return {
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
        }
    }
