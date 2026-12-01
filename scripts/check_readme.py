#!/usr/bin/env python3
"""Verify README and Markdown documentation integrity.

Checks:
  1. No `<<FILL` template markers remain in any `.md` file in the repository.
  2. Every backtick-quoted local file path in `README.md` exists on disk.
  3. Every `make <target>` referenced in `README.md` exists in `Makefile`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MAKEFILE = ROOT / "Makefile"

KNOWN_DIR_PREFIXES = (
    "backend/",
    "configs/",
    "data/",
    "deploy/",
    "docs/",
    "frontend/",
    "models/",
    "scripts/",
    ".github/",
)
KNOWN_ROOT_FILES = {
    "README.md",
    "LICENSE",
    "SECURITY.md",
    "ACCESSIBILITY.md",
    "TESTING.md",
    "MODEL_CARD.md",
    "DATA_SOURCES.md",
    "Makefile",
    "Dockerfile",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    ".env.example",
    ".gitignore",
    ".dockerignore",
    ".editorconfig",
}


def find_fill_markers() -> list[str]:
    errors: list[str] = []
    for md_path in sorted(ROOT.rglob("*.md")):
        if any(part in {"node_modules", ".venv", ".git"} for part in md_path.parts):
            continue
        text = md_path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if "<<FILL" in line:
                rel = md_path.relative_to(ROOT)
                errors.append(f"Unfilled marker in {rel}:{lineno}: {line.strip()}")
    return errors


def parse_makefile_targets() -> set[str]:
    targets: set[str] = set()
    if not MAKEFILE.exists():
        return targets
    for line in MAKEFILE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
        if match and not match.group(1).startswith("."):
            targets.add(match.group(1))
    return targets


def check_readme_paths_and_targets() -> list[str]:
    errors: list[str] = []
    if not README.exists():
        return ["README.md is missing."]

    text = README.read_text(encoding="utf-8")

    # Check backtick-quoted local file paths
    for token in re.findall(r"`([^`\n]+)`", text):
        candidate = token.strip()
        if " " in candidate or candidate.startswith(("http://", "https://", "/", "--")):
            continue
        if "*" in candidate or "<" in candidate or "{" in candidate:
            continue
        is_local_ref = candidate.startswith(KNOWN_DIR_PREFIXES) or candidate in KNOWN_ROOT_FILES
        if not is_local_ref:
            continue
        # Strip optional :line suffix
        clean_path = candidate.split(":", 1)[0].rstrip("/")
        if not (ROOT / clean_path).exists():
            errors.append(f"README.md references missing path: `{candidate}`")

    # Check `make <target>` references
    defined_targets = parse_makefile_targets()
    for match in re.finditer(r"\bmake\s+([A-Za-z0-9_.-]+)\b", text):
        target = match.group(1)
        if target not in defined_targets:
            errors.append(
                f"README.md references `make {target}`, which is not defined in Makefile."
            )

    return errors


def main() -> int:
    errors = find_fill_markers() + check_readme_paths_and_targets()
    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    print("OK: README.md and all Markdown files passed integrity checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
