#!/usr/bin/env python3
"""Download an ONNX model file and verify its SHA-256 digest before saving.

Inputs: --url (HTTPS source), --output (target path), optional --sha256 or models/checksums.txt.
Outputs: Verified model file at --output; exits non-zero on checksum mismatch or invalid URL.
Conventions: Only HTTPS URLs are accepted; temporary download is deleted on verification failure.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CHECKSUMS = ROOT / "models" / "checksums.txt"


def load_checksums(checksums_path: Path) -> dict[str, str]:
    """Parse `<sha256>  <filename>` entries from a checksums manifest."""
    mapping: dict[str, str] = {}
    if not checksums_path.exists():
        return mapping
    for raw_line in checksums_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            mapping[parts[1]] = parts[0].lower()
    return mapping


def sha256_file(path: Path) -> str:
    """Compute the hex SHA-256 digest of a file in 64 KiB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def verify_and_download(url: str, output_path: Path, expected_sha256: str) -> None:
    """Download `url` over HTTPS to a temp file, verify SHA-256, and move atomically."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Refusing non-HTTPS model URL: {url}")
    if len(expected_sha256) != 64:
        raise ValueError("Expected a 64-character hex SHA-256 digest.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output_path.parent, delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        with urllib.request.urlopen(url, timeout=60) as response, tmp_path.open("wb") as out:
            shutil.copyfileobj(response, out)
        actual = sha256_file(tmp_path)
        if actual != expected_sha256.lower():
            raise ValueError(
                f"SHA-256 mismatch for {output_path.name}: expected {expected_sha256}, got {actual}"
            )
        tmp_path.replace(output_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch and SHA-256 verify Floodline ONNX weights.")
    parser.add_argument("--url", required=True, help="HTTPS URL of the ONNX model file.")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "models" / "yolox_nano.onnx",
        help="Destination path for the verified model file.",
    )
    parser.add_argument(
        "--sha256",
        default="",
        help="Expected SHA-256 hex digest (overrides models/checksums.txt lookup).",
    )
    parser.add_argument(
        "--checksums",
        type=Path,
        default=DEFAULT_CHECKSUMS,
        help="Path to checksums.txt manifest.",
    )
    args = parser.parse_args(argv)

    expected = args.sha256.strip().lower()
    if not expected:
        manifest = load_checksums(args.checksums)
        expected = manifest.get(args.output.name, "")
    if not expected:
        print(
            f"ERROR: No SHA-256 digest found for {args.output.name} in {args.checksums}. "
            "Pass --sha256 or add an entry to models/checksums.txt.",
            file=sys.stderr,
        )
        return 1

    try:
        verify_and_download(args.url, args.output, expected)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Verified and saved {args.output} (sha256={expected})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
