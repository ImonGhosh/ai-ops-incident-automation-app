from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from pydantic import ValidationError

from app.agents.models import IncidentAnalysisInput, IncidentAnalysisOutput


class AgentRuntimeError(RuntimeError):
    """Base error raised by incident analysis runtimes."""


class AgentRuntimeConfigurationError(AgentRuntimeError):
    """Raised when an agent runtime is not configured correctly."""


class AgentRuntimeExecutionError(AgentRuntimeError):
    """Raised when an agent runtime fails while analyzing an incident."""


class AgentRuntimeValidationError(AgentRuntimeError):
    """Raised when an agent runtime returns invalid analysis output."""


@runtime_checkable
class AgentRuntime(Protocol):
    runtime_name: str
    last_tool_calls: list[str]

    def analyze_incident(
        self,
        analysis_input: IncidentAnalysisInput,
    ) -> IncidentAnalysisOutput:
        ...


def validate_runtime_output(
    output: IncidentAnalysisOutput | dict[str, Any],
    *,
    expected_incident_id: str,
) -> IncidentAnalysisOutput:
    try:
        analysis = (
            output
            if isinstance(output, IncidentAnalysisOutput)
            else IncidentAnalysisOutput.model_validate(output)
        )
        analysis.validate_incident_id(expected_incident_id)
    except (ValidationError, ValueError) as exc:
        raise AgentRuntimeValidationError(str(exc)) from exc
    return analysis


class StaticAgentRuntime:
    """Small deterministic runtime useful for tests and service wiring."""

    runtime_name = "static"

    def __init__(
        self,
        output: IncidentAnalysisOutput | dict[str, Any],
        tool_calls: list[str] | None = None,
    ) -> None:
        self.output = output
        self.last_tool_calls = list(tool_calls or [])

    def analyze_incident(
        self,
        analysis_input: IncidentAnalysisInput,
    ) -> IncidentAnalysisOutput:
        return validate_runtime_output(
            self.output,
            expected_incident_id=analysis_input.incident.id,
        )
