"""Security middlewares, per-IP token-bucket rate limiter, body-size guard, and central error handler.

Purpose:
    Harden the Floodline FastAPI application with defence-in-depth HTTP
    controls: strict Content-Security-Policy (no inline scripts/styles, no
    external CDNs), transport and cross-origin isolation headers, per-IP
    token-bucket rate limiting, streaming-safe request body size caps,
    request ID correlation, and stack-trace-free error responses.

Responsibilities:
    - Propagate or mint sanitized ``X-Request-ID`` correlation tokens.
    - Stamp ``SECURITY_HEADERS`` onto every normal and error HTTP response.
    - Reject oversized request bodies (both ``Content-Length`` and chunked
      transfer) with HTTP 413 using a pure ASGI middleware.
    - Enforce per-IP token-bucket rate limits (HTTP 429 + ``Retry-After``),
      exempting ``/healthz`` for orchestrator liveness probes.
    - Convert domain, validation, HTTP, and unexpected exceptions into a
      uniform ``error_envelope`` without leaking internal stack traces.

Inputs/Outputs:
    - Middlewares: ``RequestIdMiddleware``, ``SecurityHeadersMiddleware``,
      ``BodySizeLimitMiddleware``, ``RateLimitMiddleware``.
    - Rate limiter: ``TokenBucketRateLimiter.allow(client_key)`` -> ``(bool, int)``.
    - Exception registration: ``register_exception_handlers(app: FastAPI)``.

Units & Conventions:
    - Same-origin deployment; no wildcard CORS.
    - Body size limits in bytes (``max_body_bytes``, default 1 MiB).
    - Rate limits in requests per minute (``rate_per_min``); ``Retry-After``
      in whole seconds (ceiling).
    - ``BodySizeLimitMiddleware`` uses pure ASGI rather than Starlette's
      ``BaseHTTPMiddleware`` to avoid body-stream consumption deadlocks.
"""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.core.errors import FloodlineError, error_envelope
from backend.app.core.logging import get_logger

logger = get_logger(__name__)

# Strict CSP forbidding inline scripts/styles and external network origins.
STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data: blob:; "
    "media-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)

SECURITY_HEADERS: dict[str, str] = {
    "Content-Security-Policy": STRICT_CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def get_request_id(request: Request) -> str:
    """Return the active correlation ``request_id`` attached to ``request.state``.

    Args:
        request: Incoming FastAPI/Starlette request.

    Returns:
        Existing ``request.state.request_id`` if present, otherwise a newly
        generated 16-character hex token.
    """
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    return uuid.uuid4().hex[:16]


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Attaches a sanitized ``request_id`` to every request and echoes ``X-Request-ID``."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Validate caller-supplied ``X-Request-ID`` or mint a fresh 16-char hex ID.

        Args:
            request: Incoming HTTP request.
            call_next: Next middleware or route handler in the ASGI chain.

        Returns:
            HTTP response with ``X-Request-ID`` header set.
        """
        raw_id = request.headers.get("X-Request-ID", "").strip()
        # Reject overly long or non-alphanumeric caller IDs to prevent header/log injection.
        if raw_id and len(raw_id) <= 64 and all(c.isalnum() or c in "-_" for c in raw_id):
            req_id = raw_id
        else:
            req_id = uuid.uuid4().hex[:16]
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies hardened security headers (``SECURITY_HEADERS``) to every HTTP response."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Forward the request and stamp all ``SECURITY_HEADERS`` onto the response.

        Args:
            request: Incoming HTTP request.
            call_next: Next middleware or route handler in the ASGI chain.

        Returns:
            HTTP response with hardened security headers applied.
        """
        response = await call_next(request)
        for header_name, header_val in SECURITY_HEADERS.items():
            response.headers[header_name] = header_val
        return response


class BodySizeLimitMiddleware:
    """Pure ASGI middleware rejecting requests larger than ``max_body_bytes`` with HTTP 413."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int = 1_048_576) -> None:
        """Initialize the body-size guard.

        Args:
            app: Wrapped ASGI application.
            max_body_bytes: Maximum permitted request body size in bytes
                (clamped to at least 1,024 bytes).
        """
        self.app = app
        self._max_body_bytes = max(1024, max_body_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Enforce body-size limits on ``POST``, ``PUT``, and ``PATCH`` HTTP requests.

        Args:
            scope: ASGI connection scope.
            receive: ASGI receive coroutine.
            send: ASGI send coroutine.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Fast-path rejection when Content-Length is present and already exceeds the cap.
        headers = dict(scope.get("headers", ()))
        cl_bytes = headers.get(b"content-length")
        if cl_bytes is not None:
            try:
                if int(cl_bytes.decode("latin1")) > self._max_body_bytes:
                    await self._send_413(scope, send)
                    return
            except ValueError:
                await self._send_413(scope, send)
                return

        method = scope.get("method", "GET").upper()
        if method not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        # Buffer body up to limit+1 to handle chunked requests that omit Content-Length,
        # then replay the buffered bytes to downstream handlers via replay_receive.
        chunks: list[bytes] = []
        total = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunk = message.get("body", b"")
            total += len(chunk)
            if total > self._max_body_bytes:
                await self._send_413(scope, send)
                return
            chunks.append(chunk)
            more_body = bool(message.get("more_body", False))

        full_body = b"".join(chunks)
        sent_once = False

        async def replay_receive() -> Message:
            nonlocal sent_once
            if not sent_once:
                sent_once = True
                return {"type": "http.request", "body": full_body, "more_body": False}
            return {"type": "http.request", "body": b"", "more_body": False}

        await self.app(scope, replay_receive, send)

    async def _send_413(self, scope: Scope, send: Send) -> None:
        """Emit a structured HTTP 413 JSON response with security headers."""
        req_id = uuid.uuid4().hex[:16]
        resp = JSONResponse(
            status_code=413,
            content=error_envelope(
                "PAYLOAD_TOO_LARGE",
                f"Request body exceeds maximum allowed size of {self._max_body_bytes} bytes.",
                req_id,
            ),
            headers={"X-Request-ID": req_id, **SECURITY_HEADERS},
        )
        await resp(scope, _empty_receive, send)


async def _empty_receive() -> Message:
    """No-op ASGI receive channel used when short-circuiting with a 413 response."""
    return {"type": "http.request", "body": b"", "more_body": False}


@dataclass
class _Bucket:
    """Per-client token-bucket state tracked in monotonic seconds."""

    tokens: float
    last_refill: float


class TokenBucketRateLimiter:
    """In-memory per-IP token-bucket rate limiter."""

    def __init__(self, rate_per_min: int = 60) -> None:
        """Initialize the limiter with steady-state capacity and refill rate.

        Args:
            rate_per_min: Maximum burst capacity and requests permitted per minute
                (clamped to at least 1).
        """
        self._capacity = float(max(1, rate_per_min))
        self._refill_per_s = self._capacity / 60.0
        self._buckets: dict[str, _Bucket] = {}

    def allow(self, client_key: str) -> tuple[bool, int]:
        """Consume one token for ``client_key`` if available.

        Uses ``time.monotonic()`` so wall-clock NTP adjustments cannot freeze
        or over-refill buckets.

        Args:
            client_key: Client identifier (typically peer IP address).

        Returns:
            Tuple ``(allowed, retry_after_s)`` where ``retry_after_s`` is ``0``
            when allowed or the whole-second wait required to accrue 1 token.
        """
        now = time.monotonic()
        bucket = self._buckets.get(client_key)
        if bucket is None:
            bucket = _Bucket(tokens=self._capacity, last_refill=now)
            self._buckets[client_key] = bucket
        else:
            elapsed = max(0.0, now - bucket.last_refill)
            bucket.tokens = min(self._capacity, bucket.tokens + elapsed * self._refill_per_s)
            bucket.last_refill = now

        if bucket.tokens >= 1.0:
            bucket.tokens -= 1.0
            return True, 0

        needed = 1.0 - bucket.tokens
        retry_after = max(1, int(math.ceil(needed / max(self._refill_per_s, 1e-6))))
        return False, retry_after


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP token-bucket rate limiter returning HTTP 429 with ``Retry-After``."""

    def __init__(self, app: Any, *, rate_limit_per_min: int = 60) -> None:
        """Initialize the rate-limit middleware.

        Args:
            app: Wrapped ASGI application.
            rate_limit_per_min: Per-IP request budget per minute.
        """
        super().__init__(app)
        self._limiter = TokenBucketRateLimiter(rate_per_min=rate_limit_per_min)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Check per-IP rate limit and short-circuit with HTTP 429 if exhausted.

        Args:
            request: Incoming HTTP request.
            call_next: Next middleware or route handler in the ASGI chain.

        Returns:
            Downstream response or HTTP 429 JSON error envelope.
        """
        # Never rate-limit /healthz so container orchestrator probes stay healthy.
        if request.url.path == "/healthz":
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        allowed, retry_after = self._limiter.allow(client_ip)
        if not allowed:
            req_id = get_request_id(request)
            return JSONResponse(
                status_code=429,
                content=error_envelope(
                    "RATE_LIMIT_EXCEEDED",
                    "Too many requests. Please retry after the indicated interval.",
                    req_id,
                ),
                headers={
                    "Retry-After": str(retry_after),
                    "X-Request-ID": req_id,
                    **SECURITY_HEADERS,
                },
            )
        return await call_next(request)


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers that never leak stack traces.

    Args:
        app: FastAPI application instance on which handlers are registered.
    """

    @app.exception_handler(FloodlineError)
    async def handle_floodline_error(request: Request, exc: FloodlineError) -> JSONResponse:
        req_id = get_request_id(request)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(exc.code, exc.message, req_id),
            headers={"X-Request-ID": req_id, **SECURITY_HEADERS},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = get_request_id(request)
        return JSONResponse(
            status_code=422,
            content=error_envelope("VALIDATION_ERROR", "Request validation failed.", req_id),
            headers={"X-Request-ID": req_id, **SECURITY_HEADERS},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        req_id = get_request_id(request)
        code = "NOT_FOUND" if exc.status_code == 404 else f"HTTP_{exc.status_code}"
        msg = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(code, msg, req_id),
            headers={"X-Request-ID": req_id, **SECURITY_HEADERS},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = get_request_id(request)
        # Log only the exception class name with request_id; never expose tracebacks to clients.
        logger.error(
            "Unhandled server exception",
            extra={
                "request_id": req_id,
                "extra_fields": {"error_type": type(exc).__name__},
            },
        )
        return JSONResponse(
            status_code=500,
            content=error_envelope(
                "INTERNAL_ERROR",
                "An unexpected internal error occurred.",
                req_id,
            ),
            headers={"X-Request-ID": req_id, **SECURITY_HEADERS},
        )
