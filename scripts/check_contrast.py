#!/usr/bin/env python3
"""Verify WCAG 2.1 AA contrast ratios for Floodline design system tokens.

Parses both backend/app/static/styles/tokens.css and frontend/src/styles/tokens.css,
computes WCAG 2.1 relative luminance contrast ratios for light ("survey paper") and
dark ("night ops") themes, prints a Markdown contrast table, and exits non-zero
on any failure.

Thresholds:
  - Normal text pairs: >= 4.5:1
  - UI components and graphical indicators: >= 3.0:1
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TOKEN_FILES = [
    REPO_ROOT / "backend" / "app" / "static" / "styles" / "tokens.css",
    REPO_ROOT / "frontend" / "src" / "styles" / "tokens.css",
]

# (foreground_token, background_token, minimum_ratio, role)
CONTRAST_CHECKS: list[tuple[str, str, float, str]] = [
    ("--ink", "--bg-paper", 4.5, "Primary text on paper"),
    ("--ink", "--bg-surface", 4.5, "Primary text on surface"),
    ("--ink", "--bg-inset", 4.5, "Primary text on inset"),
    ("--ink-2", "--bg-paper", 4.5, "Secondary text on paper"),
    ("--ink-2", "--bg-surface", 4.5, "Secondary text on surface"),
    ("--signal", "--bg-paper", 4.5, "Signal priority label on paper"),
    ("--signal", "--bg-surface", 4.5, "Signal priority label on surface"),
    ("--ink-on-signal", "--signal", 4.5, "Button label on signal fill"),
    ("--water", "--bg-paper", 4.5, "Water/link text on paper"),
    ("--water", "--bg-surface", 4.5, "Water/link text on surface"),
    ("--water-fill", "--bg-surface", 3.0, "Water graphics on surface"),
    ("--ok", "--bg-paper", 4.5, "OK status text on paper"),
    ("--ok", "--bg-surface", 4.5, "OK status text on surface"),
    ("--warn", "--bg-paper", 4.5, "Warning status text on paper"),
    ("--warn", "--bg-surface", 4.5, "Warning status text on surface"),
    ("--focus-ring", "--bg-paper", 3.0, "Focus ring on paper"),
    ("--focus-ring", "--bg-surface", 3.0, "Focus ring on surface"),
    ("--hairline-strong", "--bg-surface", 3.0, "Strong hairline border on surface"),
    ("--sev-none", "--bg-surface", 4.5, "Severity none label on surface"),
    ("--sev-minor", "--bg-surface", 4.5, "Severity minor label on surface"),
    ("--sev-major", "--bg-surface", 4.5, "Severity major label on surface"),
    ("--sev-inundated", "--bg-surface", 4.5, "Severity inundated label on surface"),
    ("--road-blocked", "--bg-paper", 3.0, "Blocked road graphic on paper"),
    ("--facility", "--bg-paper", 3.0, "Facility graphic on paper"),
]


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(ch * 2 for ch in cleaned)
    if len(cleaned) != 6:
        raise ValueError(f"Unsupported hex color: {hex_color!r}")
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def _relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    channels = []
    for c in (r, g, b):
        srgb = c / 255.0
        channels.append(srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _relative_luminance(fg_hex)
    l2 = _relative_luminance(bg_hex)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def _extract_vars(block: str) -> dict[str, str]:
    return {
        name: value.upper()
        for name, value in re.findall(r"(--[a-zA-Z0-9_-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\s*;", block)
    }


def parse_tokens(css_text: str) -> tuple[dict[str, str], dict[str, str]]:
    root_match = re.search(r":root\s*\{([^}]*)\}", css_text, re.DOTALL)
    dark_match = re.search(r'\[data-theme="dark"\]\s*\{([^}]*)\}', css_text, re.DOTALL)
    if not root_match or not dark_match:
        raise ValueError("Could not locate :root and [data-theme=\"dark\"] blocks in tokens.css")
    light_tokens = _extract_vars(root_match.group(1))
    dark_tokens = dict(light_tokens)
    dark_tokens.update(_extract_vars(dark_match.group(1)))
    return light_tokens, dark_tokens


def main() -> int:
    failures: list[str] = []

    print("# Floodline WCAG 2.1 Contrast Verification\n")
    for token_path in TOKEN_FILES:
        rel_path = token_path.relative_to(REPO_ROOT)
        if not token_path.exists():
            failures.append(f"Missing token file: {rel_path}")
            continue

        light, dark = parse_tokens(token_path.read_text(encoding="utf-8"))
        print(f"## `{rel_path}`\n")
        print("| Theme | Role | Foreground | Background | Ratio | Min | Status |")
        print("|---|---|---|---|---:|---:|---|")

        for theme_name, palette in (("light", light), ("dark", dark)):
            for fg_var, bg_var, min_ratio, role in CONTRAST_CHECKS:
                fg_hex = palette.get(fg_var)
                bg_hex = palette.get(bg_var)
                if not fg_hex or not bg_hex:
                    failures.append(
                        f"{rel_path} [{theme_name}] missing token: {fg_var} or {bg_var}"
                    )
                    print(
                        f"| {theme_name} | {role} | `{fg_var}` | `{bg_var}` | "
                        f"N/A | {min_ratio:.1f}:1 | FAIL |"
                    )
                    continue
                ratio = contrast_ratio(fg_hex, bg_hex)
                passed = ratio >= min_ratio
                status = "PASS" if passed else "FAIL"
                if not passed:
                    failures.append(
                        f"{rel_path} [{theme_name}] {role} "
                        f"({fg_var}={fg_hex} on {bg_var}={bg_hex}): "
                        f"{ratio:.2f}:1 < {min_ratio:.1f}:1"
                    )
                print(
                    f"| {theme_name} | {role} | `{fg_var}` ({fg_hex}) | `{bg_var}` ({bg_hex}) "
                    f"| {ratio:.2f}:1 | {min_ratio:.1f}:1 | {status} |"
                )
        print()

    if failures:
        print("## Failures\n", file=sys.stderr)
        for item in failures:
            print(f"- {item}", file=sys.stderr)
        return 1

    print("All WCAG 2.1 contrast checks passed (100%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
