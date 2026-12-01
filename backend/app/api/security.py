"""Security middlewares, per-IP token-bucket rate limiter, body-size guard, and central error handler.

Inputs/Outputs: FastAPI/Starlette middlewares enforcing strict CSP, HSTS, COOP/CORP, rate limiting
(429 + Retry-After), body-size cap (413), request ID propagation, and stack-trace-free errors.
Conventions: Same-origin deployment; no wildcard CORS. BodySizeLimitMiddleware uses pure ASGI
to avoid Starlette BaseHTTPMiddleware body-stream consumption issues.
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
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    return uuid.uuid4().hex[:16]


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Attaches a request_id to every request and echoes X-Request-ID on responses."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        raw_id = request.headers.get("X-Request-ID", "").strip()
        if raw_id and len(raw_id) <= 64 and all(c.isalnum() or c in "-_" for c in raw_id):
            req_id = raw_id
        else:
            req_id = uuid.uuid4().hex[:16]
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies hardened security headers to every HTTP response."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        for header_name, header_val in SECURITY_HEADERS.items():
            response.headers[header_name] = header_val
        return response


class BodySizeLimitMiddleware:
    """Pure ASGI middleware rejecting requests larger than max_body_bytes with HTTP 413."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int = 1_048_576) -> None:
        self.app = app
        self._max_body_bytes = max(1024, max_body_bytes)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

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

        # Buffer body up to limit+1 to handle chunked requests without Content-Length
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
    return {"type": "http.request", "body": b"", "more_body": False}


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


class TokenBucketRateLimiter:
    """In-memory per-IP token-bucket rate limiter."""

    def __init__(self, rate_per_min: int = 60) -> None:
        self._capacity = float(max(1, rate_per_min))
        self._refill_per_s = self._capacity / 60.0
        self._buckets: dict[str, _Bucket] = {}

    def allow(self, client_key: str) -> tuple[bool, int]:
        """Consume one token for client_key; returns (allowed, retry_after_s)."""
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
    """Per-IP token-bucket rate limiter returning 429 with Retry-After header."""

    def __init__(self, app: Any, *, rate_limit_per_min: int = 60) -> None:
        super().__init__(app)
        self._limiter = TokenBucketRateLimiter(rate_per_min=rate_limit_per_min)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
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
    """Register centralized exception handlers that never leak stack traces."""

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
