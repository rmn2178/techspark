"""Verifier agent: deterministic invariant enforcement and Gemini rationale grounding.

Inputs/Outputs: Re-checks all 5 safety/operational invariants on MissionState.assignments:
1. No unit double-assigned
2. Capacity respected (assigned_people <= capacity_people)
3. No road-mobility unit routed over any blocked road edge
4. ETA recomputed from distance and speed within tolerance
5. Every numeric literal in any Gemini rationale appears in the deterministic facts payload
   (retries LLM at most twice, then falls back to labelled 'template' rationale).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from backend.app.agents.base import BaseAgent
from backend.app.agents.llm import LLMClientProtocol, NoKeyLLMClient
from backend.app.agents.response_planner import (
    build_facts_payload,
    build_planner_user_prompt,
    build_template_rationale,
)
from backend.app.agents.state import MissionState, VerifierCheck, VerifierReport
from backend.app.core.constants import MAX_LLM_RETRIES

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "response_planner.md"
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_\-])\d+(?:\.\d+)?(?![A-Za-z0-9_])")


def extract_numbers(text: str) -> list[float]:
    """Extract standalone numeric literals from rationale text (ignoring IDs like Z-01/UNIT-01)."""
    return [float(m.group(0)) for m in _NUMBER_RE.finditer(text)]


def collect_allowed_fact_numbers(facts_payload: dict[str, Any]) -> set[float]:
    """Recursively collect all numeric values present in the deterministic facts payload."""
    nums: set[float] = set()

    def _walk(obj: Any) -> None:
        if isinstance(obj, bool):
            return
        if isinstance(obj, int | float):
            nums.add(float(obj))
            nums.add(float(round(obj)))
        elif isinstance(obj, dict):
            for v in obj.values():
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(facts_payload)
    return nums


def find_ungrounded_numbers(
    text: str, allowed_numbers: set[float], tol: float = 0.11
) -> list[float]:
    """Return any numbers in rationale text that do not match a value in the facts payload."""
    bad: list[float] = []
    for num in extract_numbers(text):
        if not any(abs(num - allowed) <= tol for allowed in allowed_numbers):
            bad.append(num)
    return bad


def _check_unique_units(assignments: list[dict[str, Any]]) -> VerifierCheck:
    seen_units: set[str] = set()
    duplicates: list[str] = []
    for a in assignments:
        uid = str(a["unit_id"])
        if uid in seen_units:
            duplicates.append(uid)
        seen_units.add(uid)
    return VerifierCheck(
        name="no_unit_double_assigned",
        passed=len(duplicates) == 0,
        detail=(
            "All assigned units are unique."
            if not duplicates
            else f"Duplicate unit assignment detected: {', '.join(sorted(set(duplicates)))}"
        ),
    )


def _check_capacity(assignments: list[dict[str, Any]]) -> VerifierCheck:
    cap_violations: list[str] = []
    for a in assignments:
        cap = int(a["capacity_people"])
        assigned = int(a["assigned_people"])
        if assigned > cap or assigned < 0:
            cap_violations.append(f"{a['unit_id']}({assigned}>{cap})")
    return VerifierCheck(
        name="capacity_respected",
        passed=len(cap_violations) == 0,
        detail=(
            "Every unit assignment respects capacity_people."
            if not cap_violations
            else f"Capacity exceeded: {', '.join(cap_violations)}"
        ),
    )


def _check_no_blocked_roads(
    assignments: list[dict[str, Any]], blocked_set: set[str]
) -> VerifierCheck:
    road_violations: list[str] = []
    for a in assignments:
        if str(a.get("mobility", "")) == "road":
            used_roads = {str(r) for r in a.get("route_road_ids", [])}
            overlap = sorted(used_roads & blocked_set)
            if overlap:
                road_violations.append(f"{a['unit_id']}->{','.join(overlap)}")
    return VerifierCheck(
        name="no_blocked_road_used",
        passed=len(road_violations) == 0,
        detail=(
            "No road-mobility unit traverses a blocked road segment."
            if not road_violations
            else f"Blocked road traversal detected: {', '.join(road_violations)}"
        ),
    )


def _check_eta_tolerance(assignments: list[dict[str, Any]]) -> VerifierCheck:
    eta_violations: list[str] = []
    for a in assignments:
        dist_m = float(a.get("route_distance_m", 0.0))
        speed_kmh = float(a.get("speed_kmh", 0.0))
        reported_eta = float(a.get("eta_min", 0.0))
        if speed_kmh <= 0.0:
            eta_violations.append(f"{a['unit_id']}(invalid speed)")
            continue
        expected_eta = dist_m / (speed_kmh * 1000.0 / 60.0)
        tol_min = max(1.0, 0.05 * expected_eta)
        if abs(reported_eta - expected_eta) > tol_min:
            eta_violations.append(
                f"{a['unit_id']}(reported={reported_eta:.1f}m vs expected={expected_eta:.1f}m)"
            )
    return VerifierCheck(
        name="eta_within_tolerance",
        passed=len(eta_violations) == 0,
        detail=(
            "All ETAs match recomputed distance/speed within tolerance."
            if not eta_violations
            else f"ETA mismatch: {', '.join(eta_violations)}"
        ),
    )


def _check_rationale_numbers(
    assignments: list[dict[str, Any]], allowed_nums: set[float]
) -> VerifierCheck:
    num_violations: list[str] = []
    for a in assignments:
        if a.get("rationale_source") == "gemini":
            bad = find_ungrounded_numbers(str(a.get("rationale", "")), allowed_nums)
            if bad:
                num_violations.append(f"{a['unit_id']}:{bad}")
    return VerifierCheck(
        name="rationale_numbers_grounded",
        passed=len(num_violations) == 0,
        detail=(
            "All numbers in rationales match verified deterministic facts."
            if not num_violations
            else f"Ungrounded numbers in Gemini rationale: {', '.join(num_violations)}"
        ),
    )


def verify_plan_invariants(
    assignments: list[dict[str, Any]],
    blocked_road_ids: list[str],
    facts_payload: dict[str, Any],
) -> tuple[bool, list[VerifierCheck]]:
    """Run all 5 deterministic verification checks over a set of resource assignments."""
    blocked_set = set(blocked_road_ids)
    allowed_nums = collect_allowed_fact_numbers(facts_payload)
    checks = [
        _check_unique_units(assignments),
        _check_capacity(assignments),
        _check_no_blocked_roads(assignments, blocked_set),
        _check_eta_tolerance(assignments),
        _check_rationale_numbers(assignments, allowed_nums),
    ]
    all_passed = all(c.passed for c in checks)
    return all_passed, checks


class VerifierAgent(BaseAgent):
    """Deterministic safety and grounding verifier for resource assignments and rationales."""

    agent_name = "verifier"
    role = "Deterministic constraint verification and Gemini rationale number-grounding"

    def __init__(self, *, llm_client: LLMClientProtocol | None = None) -> None:
        self._llm: LLMClientProtocol = llm_client or NoKeyLLMClient()

    def _execute(self, state: MissionState) -> dict[str, Any]:
        facts = state.facts_payload or build_facts_payload(
            state.assignments, state.blocked_road_ids
        )
        all_passed, checks = verify_plan_invariants(
            state.assignments, state.blocked_road_ids, facts
        )

        retries_used = 0
        rationale_check = next(c for c in checks if c.name == "rationale_numbers_grounded")

        # If ONLY Gemini rationale number-grounding failed, retry at most MAX_LLM_RETRIES times
        while (
            not rationale_check.passed
            and retries_used < MAX_LLM_RETRIES
            and self._llm.mode == "gemini"
        ):
            retries_used += 1
            system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
            user_prompt = build_planner_user_prompt(
                facts,
                state.assignments,
                state.facilities,
                retry_feedback=rationale_check.detail,
            )
            llm_res = self._llm.generate_json(system_prompt, user_prompt, max_output_tokens=512)
            if (
                llm_res.ok
                and llm_res.parsed_json
                and isinstance(llm_res.parsed_json.get("rationales"), dict)
            ):
                rat_map = llm_res.parsed_json["rationales"]
                for a in state.assignments:
                    txt = rat_map.get(a["unit_id"])
                    if isinstance(txt, str) and txt.strip():
                        a["rationale"] = txt.strip()
                        a["rationale_source"] = "gemini"
            all_passed, checks = verify_plan_invariants(
                state.assignments, state.blocked_road_ids, facts
            )
            rationale_check = next(c for c in checks if c.name == "rationale_numbers_grounded")

        # Final deterministic fallback to labelled template rationale if Gemini still ungrounded
        if not rationale_check.passed:
            for a in state.assignments:
                if a.get("rationale_source") == "gemini":
                    a["rationale"] = build_template_rationale(a)
                    a["rationale_source"] = "template"
            state.rationale_source = "template"
            all_passed, checks = verify_plan_invariants(
                state.assignments, state.blocked_road_ids, facts
            )

        # Attach per-assignment check summary
        check_summary = {c.name: c.passed for c in checks}
        for a in state.assignments:
            a["constraint_checks"] = dict(check_summary)

        final_source = (
            "gemini"
            if any(a.get("rationale_source") == "gemini" for a in state.assignments)
            else "template"
        )
        state.rationale_source = final_source
        state.verifier_report = VerifierReport(
            passed=all_passed,
            checks=checks,
            retries_used=retries_used,
            rationale_source=final_source,
        )

        return {
            "mode": "deterministic",
            "tools_used": ["verify_plan_invariants"],
            "status": "completed" if all_passed else "failed",
            "input_summary": {
                "assignments_checked": len(state.assignments),
                "blocked_roads": len(state.blocked_road_ids),
            },
            "output_summary": {
                "passed": all_passed,
                "retries_used": retries_used,
                "rationale_source": final_source,
                "checks": check_summary,
            },
            "verifier_passed": all_passed,
            "notes": (
                "All deterministic constraints verified."
                if all_passed
                else "One or more deterministic plan constraints failed."
            ),
        }
