#!/bin/sh
# Repository hygiene verifier for Floodline (POSIX sh compatible).
# Checks: required root files, size under 10 MB, no .env/secrets, no forbidden directories/weights.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

FAIL=0

# 1. Required root & governance files
for f in README.md LICENSE SECURITY.md ACCESSIBILITY.md TESTING.md MODEL_CARD.md DATA_SOURCES.md \
         .gitignore .env.example Makefile Procfile pyproject.toml \
         requirements.txt requirements-dev.txt docs/PROBLEM_STATEMENT.md docs/TRACEABILITY.md; do
  if [ ! -f "$f" ]; then
    echo "FAIL: missing required file $f"
    FAIL=1
  fi
done

# 2. Forbidden tracked/present files and directories
for d in node_modules .venv venv dist; do
  if [ -d "$d" ]; then
    echo "FAIL: forbidden directory present: $d"
    FAIL=1
  fi
done

if [ -f ".env" ]; then
  echo "FAIL: .env file must not be committed"
  FAIL=1
fi

# 3. Large binary weights check
WEIGHTS=$(find . -maxdepth 4 \( -name "*.pt" -o -name "*.pth" -o -name "*.ckpt" -o -name "*.safetensors" \) 2>/dev/null || true)
if [ -n "$WEIGHTS" ]; then
  echo "FAIL: large model weights found: $WEIGHTS"
  FAIL=1
fi

# 4. Secret pattern scan across source and docs (excluding tests that intentionally test redaction)
SECRETS=$(grep -rnE "AIza[0-9A-Za-z_-]{20,}" backend/app frontend/src deploy configs docs README.md 2>/dev/null || true)
if [ -n "$SECRETS" ]; then
  echo "FAIL: potential API key found: $SECRETS"
  FAIL=1
fi

# 5. Repository size under 10 MB (10240 KB), excluding .git and ephemeral tool caches
SIZE_KB=$(du -sk \
  --exclude=.git \
  --exclude=__pycache__ \
  --exclude=.mypy_cache \
  --exclude=.pytest_cache \
  --exclude=.ruff_cache \
  --exclude=.hypothesis \
  --exclude=.coverage \
  --exclude=coverage.xml \
  . | awk '{print $1}')
if [ "$SIZE_KB" -ge 10240 ]; then
  echo "FAIL: repository size ${SIZE_KB} KB exceeds 10240 KB (10 MB) limit"
  FAIL=1
fi

if [ "$FAIL" -ne 0 ]; then
  exit 1
fi

echo "OK: repository hygiene passed (${SIZE_KB} KB < 10240 KB, zero secrets, all required files present)."
