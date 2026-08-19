import json
from pathlib import Path

import pytest

from app.agents.artifacts import (
    ANALYSIS_FILE_NAME,
    LOGS_FILE_NAME,
    REDACTED_EMAIL,
    REDACTED_VALUE,
    TRUNCATION_SUFFIX,
    IncidentAnalysisArtifactError,
    load_incident_logs_payload,
    load_sanitized_log_evidence,
    redact_sensitive_values,
    resolve_incident_analysis_path,
    resolve_incident_logs_path,
    write_incident_analysis_output,
)
from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.core.runtime_paths import RuntimePaths


def runtime_paths_for(tmp_path: Path) -> RuntimePaths:
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    return runtime_paths


def write_logs_payload(
    runtime_paths: RuntimePaths,
    incident_id: str,
    payload: dict,
) -> Path:
    incident_dir = runtime_paths.incidents / incident_id
    incident_dir.mkdir(parents=True, exist_ok=True)
    logs_path = incident_dir / LOGS_FILE_NAME
    logs_path.write_text(json.dumps(payload), encoding="utf-8")
    return logs_path


def build_log_record(index: int = 0, body: str | None = None) -> dict:
    return {
        "timestamp": "2026-08-13T10:00:00Z",
        "severity_text": "ERROR",
        "service": "demo-order-service",
        "environment": "local",
        "message": "payment failed for user test@example.com",
        "body": body
        or (
            "Authorization: Bearer abc123 "
            "password=super-secret "
            f"record={index} email=test@example.com"
        ),
        "error_category": "payment_timeout",
        "error_type": "TimeoutError",
        "error_message": "token=abc123 request timed out",
        "labels": {
            "service": "demo-order-service",
            "authorization": "Bearer abc123",
        },
        "attributes": {
            "api_key": "key-123",
            "nested": {
                "email": "operator@example.com",
                "details": ["client_secret=hidden"],
            },
        },
    }


def build_analysis_output() -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id="incident-123",
        summary="Runtime error detected in the demo service.",
        severity="high",
        confidence=0.8,
        suspected_root_cause="The demo route raised a controlled exception.",
        evidence=[
            AnalysisEvidenceItem(
                type="log",
                source="logs.json#records[0]",
                detail="The log contains a RuntimeError.",
            )
        ],
        recommended_actions=["Inspect the demo error route."],
        slack_message="demo-order-service has a high-severity runtime error.",
        ticket_title="demo-order-service RuntimeError",
        ticket_body="The incident should be investigated using the attached logs.",
    )


def test_resolve_incident_artifact_paths_are_under_incident_directory(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)

    logs_path = resolve_incident_logs_path(runtime_paths, "incident-123")
    analysis_path = resolve_incident_analysis_path(runtime_paths, "incident-123")

    assert logs_path == runtime_paths.incidents / "incident-123" / LOGS_FILE_NAME
    assert analysis_path == runtime_paths.incidents / "incident-123" / ANALYSIS_FILE_NAME


def test_resolve_incident_logs_path_rejects_unsafe_incident_id(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)

    with pytest.raises(ValueError, match="unsupported|traversal|path segment"):
        resolve_incident_logs_path(runtime_paths, "../incident")


def test_load_incident_logs_payload_requires_existing_json_object(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)

    with pytest.raises(IncidentAnalysisArtifactError, match="Missing incident log evidence"):
        load_incident_logs_payload(runtime_paths, "incident-123")

    logs_path = write_logs_payload(runtime_paths, "incident-123", {"records": []})
    assert load_incident_logs_payload(runtime_paths, "incident-123") == {"records": []}

    logs_path.write_text("not-json", encoding="utf-8")
    with pytest.raises(IncidentAnalysisArtifactError, match="Invalid JSON"):
        load_incident_logs_payload(runtime_paths, "incident-123")

    logs_path.write_text("[]", encoding="utf-8")
    with pytest.raises(IncidentAnalysisArtifactError, match="JSON object"):
        load_incident_logs_payload(runtime_paths, "incident-123")


def test_load_sanitized_log_evidence_truncates_records_and_body(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    long_body = "x" * 80
    write_logs_payload(
        runtime_paths,
        "incident-123",
        {
            "incident_id": "incident-123",
            "records": [
                build_log_record(0, body=long_body),
                build_log_record(1),
            ],
        },
    )

    records = load_sanitized_log_evidence(
        runtime_paths,
        "incident-123",
        max_records=1,
        max_body_chars=40,
    )

    assert len(records) == 1
    assert records[0].source == "logs.json#records[0]"
    assert len(records[0].body) == 40
    assert records[0].body.endswith(TRUNCATION_SUFFIX)


def test_load_sanitized_log_evidence_redacts_sensitive_values(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    write_logs_payload(
        runtime_paths,
        "incident-123",
        {
            "incident_id": "incident-123",
            "records": [build_log_record()],
        },
    )

    record = load_sanitized_log_evidence(
        runtime_paths,
        "incident-123",
        max_records=10,
    )[0]

    assert REDACTED_EMAIL in record.message
    assert "test@example.com" not in record.message
    assert f"Bearer {REDACTED_VALUE}" in record.body
    assert "abc123" not in record.error_message
    assert record.labels["authorization"] == REDACTED_VALUE
    assert record.attributes["api_key"] == REDACTED_VALUE
    assert record.attributes["nested"]["email"] == REDACTED_EMAIL
    assert REDACTED_VALUE in record.attributes["nested"]["details"][0]


def test_load_sanitized_log_evidence_rejects_invalid_payload_shape(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    write_logs_payload(
        runtime_paths,
        "incident-123",
        {
            "incident_id": "other-incident",
            "records": [build_log_record()],
        },
    )

    with pytest.raises(IncidentAnalysisArtifactError, match="different incident"):
        load_sanitized_log_evidence(runtime_paths, "incident-123", max_records=10)

    write_logs_payload(runtime_paths, "incident-123", {"records": {}})
    with pytest.raises(IncidentAnalysisArtifactError, match="records list"):
        load_sanitized_log_evidence(runtime_paths, "incident-123", max_records=10)

    write_logs_payload(runtime_paths, "incident-123", {"records": []})
    with pytest.raises(IncidentAnalysisArtifactError, match="does not contain"):
        load_sanitized_log_evidence(runtime_paths, "incident-123", max_records=10)


def test_load_sanitized_log_evidence_rejects_invalid_limits(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)

    with pytest.raises(IncidentAnalysisArtifactError, match="Maximum log records"):
        load_sanitized_log_evidence(runtime_paths, "incident-123", max_records=0)

    with pytest.raises(IncidentAnalysisArtifactError, match="Maximum log body"):
        load_sanitized_log_evidence(
            runtime_paths,
            "incident-123",
            max_records=1,
            max_body_chars=0,
        )


def test_redact_sensitive_values_handles_nested_structures():
    redacted = redact_sensitive_values(
        {
            "password": "secret",
            "message": "contact test@example.com with token=abc123",
            "items": [{"authorization": "Bearer token"}],
        }
    )

    assert redacted["password"] == REDACTED_VALUE
    assert REDACTED_EMAIL in redacted["message"]
    assert "abc123" not in redacted["message"]
    assert redacted["items"][0]["authorization"] == REDACTED_VALUE


def test_write_incident_analysis_output_writes_valid_analysis_json(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    analysis = build_analysis_output()

    analysis_path = write_incident_analysis_output(runtime_paths, analysis)

    assert analysis_path == runtime_paths.incidents / "incident-123" / ANALYSIS_FILE_NAME
    payload = json.loads(analysis_path.read_text(encoding="utf-8"))
    assert payload["incident_id"] == "incident-123"
    assert payload["evidence"][0]["type"] == "log"
