#!/usr/bin/env bash
# Repository hygiene verifier for Floodline.
# Checks: repo size < 10 MB, no .env or secret patterns, no forbidden directories/binaries,
# and presence of required root documentation and config files.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

FAIL=0

# 1. Required root files
REQUIRED_FILES=(
  "README.md"
  "LICENSE"
  "SECURITY.md"
  "ACCESSIBILITY.md"
  "TESTING.md"
  "MODEL_CARD.md"
  "DATA_SOURCES.md"
  ".gitignore"
  ".env.example"
  "Makefile"
  "Dockerfile"
  "pyproject.toml"
  "requirements.txt"
)

for f in "${REQUIRED_FILES[@]}"; do
  if [[ ! -f "${f}" ]]; then
    echo "FAIL: Missing required root file: ${f}" >&2
    FAIL=1
  fi
done

# 2. Forbidden files / directories
if [[ -f ".env" ]]; then
  echo "FAIL: Committed or present .env file detected." >&2
  FAIL=1
fi

for forbidden_dir in "node_modules" ".venv" "venv"; do
  if [[ -d "${forbidden_dir}" ]]; then
    echo "FAIL: Forbidden directory present in repo root: ${forbidden_dir}" >&2
    FAIL=1
  fi
done

# 3. Large binaries / model weights (> 2 MB or *.onnx/*.pt/*.pth)
while IFS= read -r -d '' model_file; do
  echo "FAIL: Model weight file must not be in repo: ${model_file}" >&2
  FAIL=1
done < <(find . -maxdepth 4 \( -name '*.onnx' -o -name '*.pt' -o -name '*.pth' \) -not -path './.git/*' -print0)

while IFS= read -r -d '' big_file; do
  echo "FAIL: File exceeds 2 MB limit: ${big_file}" >&2
  FAIL=1
done < <(find . -type f -size +2048k -not -path './.git/*' -not -path './node_modules/*' -not -path './.venv/*' -print0)

# 4. Total repository size < 10 MB (excluding .git, node_modules, .venv)
TOTAL_KB="$(du -sk --exclude='.git' --exclude='node_modules' --exclude='.venv' . | awk '{print $1}')"
MAX_KB=10240
if (( TOTAL_KB > MAX_KB )); then
  echo "FAIL: Repository working tree size (${TOTAL_KB} KB) exceeds 10 MB (${MAX_KB} KB)." >&2
  FAIL=1
fi

# 5. Basic secret pattern scan across tracked/working text files (excluding .git)
SECRET_REGEX='(AIza[0-9A-Za-z_-]{35}|sk-[0-9A-Za-z]{20,}|ghp_[0-9A-Za-z]{36}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----)'
if grep -rnE --exclude-dir=.git --exclude-dir=__pycache__ --exclude-dir=.pytest_cache --exclude-dir=.mypy_cache --exclude-dir=.ruff_cache --exclude='*.mp4' --exclude='*.npz' --exclude='*.png' --exclude='*.woff2' "${SECRET_REGEX}" . >/dev/null 2>&1; then
  echo "FAIL: Potential hardcoded secret detected in repository files!" >&2
  grep -rnE --exclude-dir=.git --exclude-dir=__pycache__ --exclude='*.mp4' --exclude='*.npz' --exclude='*.png' --exclude='*.woff2' "${SECRET_REGEX}" . >&2 || true
  FAIL=1
fi

if (( FAIL != 0 )); then
  exit 1
fi

echo "OK: Repository hygiene checks passed (size=${TOTAL_KB} KB / limit=${MAX_KB} KB)."
