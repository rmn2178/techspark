# Accessibility Statement & Verification Log

Floodline targets **WCAG 2.1 Level AA** across both the light ("survey paper") and dark ("night ops") themes.

## WCAG 2.1 AA Implementation Checklist

| Criterion | How Met in Floodline | Key File(s) |
|-----------|----------------------|-------------|
| **1.1.1 Non-text Content** | Map entities are duplicated in interactive tables/lists; severity uses distinct shapes, hatch patterns, and text labels; decorative SVGs use `aria-hidden="true"`. | `backend/app/static/` |
| **1.2.2 Captions / Audio Description** | Annotated UAV video includes a generated WebVTT text track (`captions.vtt`) describing detections and coordinates over time, plus a synced detection table. | `backend/app/perception/captions.py`, `backend/app/api/routes_exports.py` |
| **1.3.1 Info & Relationships** | Semantic landmarks (`<header>`, `<nav>`, `<main>`, `<aside>`), single `<h1>` per view, ordered heading levels, associated `<label>` elements, and proper `<table>` headers (`<th scope>`). | `backend/app/static/` |
| **1.4.1 Use of Color** | Inundation severity (`none`, `minor`, `major`, `inundated`) and object classes (`person`, `vehicle`, `building`, `flooded_area`) combine colour-blind-safe fills, ink outlines, distinct shapes/hatching, and explicit text labels. | `backend/app/static/styles/tokens.css`, `backend/app/static/styles/components.css` |
| **1.4.3 Contrast (Minimum) & 1.4.11 Non-text Contrast** | All text pairs verified ≥ 4.5:1 and UI/graphic tokens ≥ 3.0:1 in both light and dark themes by automated CI script. | `backend/app/static/styles/tokens.css`, `scripts/check_contrast.py` |
| **1.4.10 Reflow & 1.4.4 Resize Text** | Responsive layout stacks cleanly below 1100 px and remains usable at 320 px viewport width and 200% browser zoom without horizontal page scroll. | `backend/app/static/styles/layout.css` |
| **2.1.1 Keyboard & 2.1.2 No Keyboard Trap** | All views, layer toggles, zone lists, video controls, and tables are reachable via `Tab`/`Shift+Tab` with no focus traps; custom shortcuts are suppressed inside form inputs. | `backend/app/static/` |
| **2.4.1 Bypass Blocks & 2.4.2 Page Titled** | Skip-to-main-content link at top of page; route changes update `document.title` and move focus to the active view's `<h1>`. | `backend/app/static/` |
| **2.4.7 Focus Visible** | High-contrast 3 px focus ring (`--focus-ring`) preserved across themes and forced-colors mode. | `backend/app/static/styles/base.css` |
| **2.3.3 Animation from Interactions** | Minimal functional motion only; disabled under `@media (prefers-reduced-motion: reduce)`. | `backend/app/static/styles/base.css` |
| **4.1.3 Status Messages** | Single polite `aria-live` announcer region communicates mission status, route changes, and selection sync without stealing focus. | `backend/app/static/` |

## Keyboard Shortcut Map

Shortcuts are disabled whenever focus is inside an `<input>`, `<textarea>`, or `<select>` element:

| Key | Action |
|-----|--------|
| `J` / `K` | Select next / previous priority zone |
| `Space` | Play / pause annotated UAV video (in Video view) |
| `[` / `]` | Scrub video backward / forward by one frame step |
| `?` | Open / close keyboard shortcuts help dialog |
| `Escape` | Close help dialog and restore focus |

## Map & Video Alternatives

- **Map alternative:** Every map object (priority zone, georeferenced detection, flooded building, blocked road, and assigned route) appears in a keyboard-navigable table or list. Selecting a row highlights the corresponding map feature and announces the selection via `aria-live`.
- **Video alternative:** The Video view pairs native HTML5 `<video controls>` with a generated WebVTT caption track (`/api/v1/runs/{run_id}/captions.vtt`) and a synchronized live detection table whose rows seek the video on activation.

## Contrast Verification

Automated contrast verification is executed in `make check` and CI via:

```bash
python3 scripts/check_contrast.py
```

The script parses light and dark CSS custom properties in `backend/app/static/styles/tokens.css` and fails if any foreground/background text pair drops below `4.5:1` or any UI/graphic token pair drops below `3.0:1`.

## Manual Test Log (Honest Record)

| Date | Check Performed | Result | Notes |
|------|-----------------|--------|-------|
| 2025-12-01 | Automated token contrast verification (`scripts/check_contrast.py`) | Verified in `make check` / CI | Covers both light ("survey paper") and dark ("night ops") palettes. |
| 2025-12-01 | Semantic landmarks, focus styles, reduced-motion, forced-colors CSS review | Verified in static stylesheets | Checked `base.css`, `layout.css`, `components.css`, `tokens.css`, `print.css`. |
| — | **Screen-reader testing (NVDA / VoiceOver / JAWS)** | **Not performed in CI** | No live screen-reader smoke test was executed in this headless automated environment. |
