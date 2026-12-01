"""Cloud Logging-compatible structured JSON logger with secret redaction.

Inputs/Outputs: Structured JSON lines to stdout with severity, request_id, and redacted fields.
Conventions: Never log API keys, bearer tokens, or secret payloads.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any

SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"(?i)(api[_-]?key|secret|token|authorization)\s*[:=]\s*['\"]?[^\s,'\"]+"),
)


def redact_text(value: str) -> str:
    """Redact potential secret patterns from log strings."""
    out = value
    for pat in SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys and string values."""
    redacted: dict[str, Any] = {}
    for k, v in data.items():
        lower_k = k.lower()
        if any(s in lower_k for s in ("key", "secret", "token", "password", "auth")):
            redacted[k] = "[REDACTED]"
        elif isinstance(v, str):
            redacted[k] = redact_text(v)
        elif isinstance(v, dict):
            redacted[k] = redact_mapping(v)
        else:
            redacted[k] = v
    return redacted


class CloudJsonFormatter(logging.Formatter):
    """Formats log records as Cloud Logging-compatible JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        request_id = getattr(record, "request_id", None)
        if request_id:
            payload["request_id"] = str(request_id)
        trace = getattr(record, "trace", None)
        if trace:
            payload["logging.googleapis.com/trace"] = str(trace)
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(redact_mapping(extra))
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured JSON stdout logging."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(CloudJsonFormatter())
    root.handlers = [handler]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
