import pytest

from app.agents.models import (
    AgentRuntimeLimits,
    AnalysisEvidenceItem,
    IncidentAnalysisIncidentContext,
    IncidentAnalysisInput,
    IncidentAnalysisOutput,
    SanitizedLogEvidenceRecord,
)
from app.agents.runtime import (
    AgentRuntime,
    AgentRuntimeConfigurationError,
    AgentRuntimeError,
    AgentRuntimeExecutionError,
    AgentRuntimeValidationError,
    StaticAgentRuntime,
    validate_runtime_output,
)


def build_input(incident_id: str = "incident-123") -> IncidentAnalysisInput:
    return IncidentAnalysisInput(
        incident=IncidentAnalysisIncidentContext(
            id=incident_id,
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            environment="local",
            severity="high",
            status="queued",
            occurrence_count=1,
        ),
        logs=[
            SanitizedLogEvidenceRecord(
                source="logs.json#records[0]",
                severity_text="ERROR",
                service="demo-order-service",
                environment="local",
                message="RuntimeError raised",
                body="RuntimeError raised",
                error_type="RuntimeError",
            )
        ],
        limits=AgentRuntimeLimits(
            max_log_records=20,
            max_tool_calls=20,
            max_search_results=50,
            max_file_read_bytes=200_000,
        ),
    )


def build_output(incident_id: str = "incident-123") -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id=incident_id,
        summary="The demo service raised a runtime exception.",
        severity="high",
        confidence=0.8,
        suspected_root_cause="A controlled runtime exception was triggered.",
        evidence=[
            AnalysisEvidenceItem(
                type="log",
                source="logs.json#records[0]",
                detail="The log records a RuntimeError.",
            )
        ],
        recommended_actions=["Inspect the controlled error route."],
        slack_message="demo-order-service raised a high-severity RuntimeError.",
        ticket_title="demo-order-service RuntimeError",
        ticket_body="Investigate the controlled runtime exception route.",
    )


def test_static_runtime_is_protocol_compatible():
    runtime = StaticAgentRuntime(build_output())

    assert isinstance(runtime, AgentRuntime)
    assert runtime.runtime_name == "static"


def test_validate_runtime_output_accepts_output_model():
    output = build_output()

    validated = validate_runtime_output(
        output,
        expected_incident_id="incident-123",
    )

    assert validated is output


def test_validate_runtime_output_accepts_output_dict():
    output = build_output().model_dump()

    validated = validate_runtime_output(
        output,
        expected_incident_id="incident-123",
    )

    assert isinstance(validated, IncidentAnalysisOutput)
    assert validated.incident_id == "incident-123"


def test_validate_runtime_output_rejects_mismatched_incident_id():
    with pytest.raises(AgentRuntimeValidationError, match="does not match"):
        validate_runtime_output(
            build_output(incident_id="other-incident"),
            expected_incident_id="incident-123",
        )


def test_validate_runtime_output_rejects_invalid_output_dict():
    output = build_output().model_dump()
    output["evidence"] = []

    with pytest.raises(AgentRuntimeValidationError, match="evidence"):
        validate_runtime_output(
            output,
            expected_incident_id="incident-123",
        )


def test_static_runtime_validates_output_against_input_incident():
    runtime = StaticAgentRuntime(build_output(incident_id="other-incident"))

    with pytest.raises(AgentRuntimeValidationError, match="does not match"):
        runtime.analyze_incident(build_input(incident_id="incident-123"))


def test_runtime_error_classes_share_common_base():
    assert issubclass(AgentRuntimeConfigurationError, AgentRuntimeError)
    assert issubclass(AgentRuntimeExecutionError, AgentRuntimeError)
    assert issubclass(AgentRuntimeValidationError, AgentRuntimeError)
