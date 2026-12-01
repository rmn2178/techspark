# Multi-stage Dockerfile for Floodline
# Stage 1: Build wheelhouse for pinned runtime dependencies
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt .
RUN pip wheel --wheel-dir /wheels -r requirements.txt

# Stage 2: Minimal non-root runtime image (no build tools or dev dependencies)
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    APP_ENV=production \
    DETECTOR_BACKEND=reference \
    EDGE_PROFILE=cpu

RUN groupadd --system --gid 10001 floodline \
    && useradd --system --uid 10001 --gid floodline --home-dir /app --shell /usr/sbin/nologin floodline

WORKDIR /app

COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels /wheels/*.whl \
    && rm -rf /wheels

COPY backend/ ./backend/
COPY configs/ ./configs/
COPY data/demo/ ./data/demo/
COPY frontend/ ./frontend/
COPY models/README.md models/checksums.txt ./models/

RUN chown -R floodline:floodline /app

USER floodline

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python3 -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/healthz', timeout=3)" || exit 1

CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
