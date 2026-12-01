"""Base agent contract and immutable AgentTraceEntry model.

Inputs/Outputs: BaseAgent.run(state) executes an agent stage and appends an AgentTraceEntry.
Conventions: Duration recorded in milliseconds; mode explicitly states deterministic|gemini|template.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import Field

from backend.app.core.compat import StrictModel

AgentMode = Literal["deterministic", "gemini", "template", "degraded"]
AgentStatus = Literal["completed", "degraded", "failed"]


class AgentTraceEntry(StrictModel):
    """Immutable audit record for one specialized agent execution."""

    agent_name: str
    role: str
    mode: AgentMode
    tools_used: list[str] = Field(default_factory=list)
    duration_ms: float = Field(..., ge=0.0)
    status: AgentStatus = "completed"
    input_summary: dict[str, Any] = Field(default_factory=dict)
    output_summary: dict[str, Any] = Field(default_factory=dict)
    verifier_passed: bool | None = None
    notes: str = ""


class BaseAgent(ABC):
    """Abstract base class for Floodline's six specialized decision-support agents."""

    agent_name: str = "base_agent"
    role: str = "Base Agent"

    def run(self, state: Any) -> Any:
        """Execute this agent stage and append a timed AgentTraceEntry to state.trace."""
        t0 = time.perf_counter()
        result_meta = self._execute(state)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        entry = AgentTraceEntry(
            agent_name=self.agent_name,
            role=self.role,
            mode=result_meta.get("mode", "deterministic"),
            tools_used=list(result_meta.get("tools_used", [])),
            duration_ms=duration_ms,
            status=result_meta.get("status", "completed"),
            input_summary=dict(result_meta.get("input_summary", {})),
            output_summary=dict(result_meta.get("output_summary", {})),
            verifier_passed=result_meta.get("verifier_passed"),
            notes=str(result_meta.get("notes", "")),
        )
        state.trace = [*state.trace, entry]
        return state

    @abstractmethod
    def _execute(self, state: Any) -> dict[str, Any]:
        """Run stage logic on shared MissionState and return trace metadata."""
        ...
