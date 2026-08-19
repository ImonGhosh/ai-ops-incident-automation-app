from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.agents.models import (
    AgentRuntimeLimits,
    AnalysisEvidenceItem,
    IncidentAnalysisIncidentContext,
    IncidentAnalysisInput,
    IncidentAnalysisOutput,
    RepositoryContext,
    RepositorySnapshotContext,
    SanitizedLogEvidenceRecord,
)


def build_limits() -> AgentRuntimeLimits:
    return AgentRuntimeLimits(
        max_log_records=20,
        max_tool_calls=20,
        max_search_results=50,
        max_file_read_bytes=200_000,
    )


def build_incident_context() -> IncidentAnalysisIncidentContext:
    return IncidentAnalysisIncidentContext(
        id="incident-123",
        title="demo-order-service: RuntimeError",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        status="queued",
        fingerprint="fingerprint",
        first_seen_at=datetime(2026, 8, 13, 10, 0, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 8, 13, 10, 1, tzinfo=timezone.utc),
        occurrence_count=2,
        summary="2 matching log occurrence(s).",
    )


def build_log_record(source: str = "logs.json#records[0]") -> SanitizedLogEvidenceRecord:
    return SanitizedLogEvidenceRecord(
        source=source,
        timestamp=datetime(2026, 8, 13, 10, 0, tzinfo=timezone.utc),
        severity_text="ERROR",
        service="demo-order-service",
        environment="local",
        message="controlled runtime exception",
        body="RuntimeError: controlled runtime exception",
        error_category="runtime_exception",
        error_type="RuntimeError",
        error_message="controlled runtime exception",
        labels={"service": "demo-order-service", "environment": "local"},
        attributes={"trace_id": "[REDACTED]"},
    )


def build_repository_context() -> RepositoryContext:
    return RepositoryContext(
        repository_connection_id="repo-123",
        provider="github",
        owner="example",
        repo="demo-order-service",
        default_branch="main",
        snapshot=RepositorySnapshotContext(
            id="snapshot-123",
            repository_connection_id="repo-123",
            commit_sha="a" * 40,
            branch="main",
            snapshot_local_path="C:/runtime/repos/repo-123/snapshots/" + ("a" * 40),
        ),
        config_files=["pyproject.toml"],
        github_workflows=[".github/workflows/test.yml"],
    )


def build_output() -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id="incident-123",
        summary="A controlled runtime exception is being raised by the demo error route.",
        severity="high",
        confidence=0.86,
        suspected_root_cause="The demo error endpoint intentionally raises RuntimeError.",
        evidence=[
            AnalysisEvidenceItem(
                type="log",
                source="logs.json#records[0]",
                detail="The log records a RuntimeError from demo-order-service.",
            ),
            AnalysisEvidenceItem(
                type="code",
                source="backend/app/api/routes/test_errors.py",
                detail="The route contains the controlled runtime exception path.",
            ),
        ],
        recommended_actions=["Disable the test error trigger outside local testing."],
        slack_message="demo-order-service has a high-severity RuntimeError.",
        ticket_title="demo-order-service RuntimeError",
        ticket_body="Investigate the controlled runtime exception route.",
    )


def test_incident_analysis_input_accepts_required_context():
    payload = IncidentAnalysisInput(
        incident=build_incident_context(),
        logs=[build_log_record()],
        repository=build_repository_context(),
        limits=build_limits(),
    )

    assert payload.incident.id == "incident-123"
    assert payload.logs[0].source == "logs.json#records[0]"
    assert payload.repository is not None
    assert payload.repository.snapshot.commit_sha == "a" * 40
    assert payload.limits.max_tool_calls == 20


def test_incident_analysis_input_requires_log_records():
    with pytest.raises(ValidationError, match="logs"):
        IncidentAnalysisInput(
            incident=build_incident_context(),
            logs=[],
            repository=build_repository_context(),
            limits=build_limits(),
        )


def test_runtime_limits_require_positive_values():
    with pytest.raises(ValidationError, match="max_tool_calls"):
        AgentRuntimeLimits(
            max_log_records=20,
            max_tool_calls=0,
            max_search_results=50,
            max_file_read_bytes=200_000,
        )


def test_analysis_output_accepts_valid_contract():
    output = build_output()

    assert output.severity == "high"
    assert output.confidence == 0.86
    output.validate_incident_id("incident-123")


@pytest.mark.parametrize("severity", ["debug", "warning", "fatal"])
def test_analysis_output_rejects_unsupported_severity(severity: str):
    with pytest.raises(ValidationError, match="severity"):
        IncidentAnalysisOutput(
            **{
                **build_output().model_dump(),
                "severity": severity,
            }
        )


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_analysis_output_rejects_confidence_outside_range(confidence: float):
    with pytest.raises(ValidationError, match="confidence"):
        IncidentAnalysisOutput(
            **{
                **build_output().model_dump(),
                "confidence": confidence,
            }
        )


def test_analysis_output_requires_at_least_one_evidence_item():
    with pytest.raises(ValidationError, match="evidence"):
        IncidentAnalysisOutput(
            **{
                **build_output().model_dump(),
                "evidence": [],
            }
        )


def test_analysis_output_requires_log_evidence():
    with pytest.raises(ValidationError, match="log evidence"):
        IncidentAnalysisOutput(
            **{
                **build_output().model_dump(),
                "evidence": [
                    {
                        "type": "code",
                        "source": "backend/app/main.py",
                        "detail": "Only code evidence is present.",
                    }
                ],
            }
        )


def test_analysis_output_rejects_empty_recommended_actions():
    with pytest.raises(ValidationError, match="Recommended actions"):
        IncidentAnalysisOutput(
            **{
                **build_output().model_dump(),
                "recommended_actions": ["Investigate logs.", "  "],
            }
        )


def test_analysis_output_validates_matching_incident_id():
    output = build_output()

    with pytest.raises(ValueError, match="does not match"):
        output.validate_incident_id("other-incident")
