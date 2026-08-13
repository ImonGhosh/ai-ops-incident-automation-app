from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.runtime_paths import RuntimePaths
from app.logs.normalization import NormalizedLogRecord
from app.services.incident_evidence_service import (
    IncidentEvidenceError,
    get_incident_artifact_dir,
    resolve_incident_artifact_path,
    validate_incident_id,
    write_incident_log_evidence,
)


def make_normalized_record(
    message: str,
    *,
    attributes=None,
) -> NormalizedLogRecord:
    timestamp = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    return NormalizedLogRecord(
        timestamp=timestamp,
        labels={"service": "orders", "environment": "local"},
        body=message,
        message=message,
        service="orders",
        environment="local",
        severity_text="ERROR",
        severity_number=17,
        event_name="test.logger",
        error_category=None,
        error_type="RuntimeError",
        error_message=message,
        component="worker",
        endpoint="/jobs",
        dependency=None,
        trace_id="trace-123",
        span_id="span-123",
        request_id="request-123",
        attributes=attributes or {"body_parse_format": "plain_text"},
        raw={
            "labels": {"service": "orders", "environment": "local"},
            "value": ["1786010400000000000", message],
            "stream": {"stream": {"service": "orders"}},
        },
    )


def test_write_incident_log_evidence_creates_logs_json(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 5, tzinfo=timezone.utc)

    evidence_path = write_incident_log_evidence(
        runtime_paths=runtime_paths,
        incident_id="incident-123",
        fingerprint="fingerprint-abc",
        log_connection_id="loki-123",
        query='{service="orders"}',
        start=start,
        end=end,
        records=[make_normalized_record("worker failed")],
        app_settings=Settings(env_values={}),
    )

    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert evidence_path == (
        runtime_paths.incidents / "incident-123" / "logs.json"
    ).resolve()
    assert payload["incident_id"] == "incident-123"
    assert payload["fingerprint"] == "fingerprint-abc"
    assert payload["source"] == {
        "provider": "loki",
        "log_connection_id": "loki-123",
        "query": '{service="orders"}',
        "start": "2026-08-06T10:00:00Z",
        "end": "2026-08-06T10:05:00Z",
    }
    assert payload["record_count"] == 1
    assert payload["retained_record_count"] == 1
    assert payload["truncated"] is False
    assert payload["records"][0]["message"] == "worker failed"
    assert payload["records"][0]["timestamp"] == "2026-08-06T10:00:00Z"
    assert payload["records"][0]["raw"]["value"] == [
        "1786010400000000000",
        "worker failed",
    ]


def test_write_incident_log_evidence_enforces_record_limit(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    records = [
        make_normalized_record("first"),
        make_normalized_record("second"),
        make_normalized_record("third"),
    ]

    evidence_path = write_incident_log_evidence(
        runtime_paths=runtime_paths,
        incident_id="incident-123",
        fingerprint="fingerprint-abc",
        log_connection_id=None,
        query="{job=\"api\"}",
        start=datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc),
        end=datetime(2026, 8, 6, 10, 1, tzinfo=timezone.utc),
        records=records,
        app_settings=Settings(env_values={"INCIDENT_EVIDENCE_MAX_RECORDS": "2"}),
    )

    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert payload["record_count"] == 3
    assert payload["retained_record_count"] == 2
    assert payload["truncated"] is True
    assert [record["message"] for record in payload["records"]] == ["first", "second"]


def test_write_incident_log_evidence_overwrites_existing_file(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    kwargs = {
        "runtime_paths": runtime_paths,
        "incident_id": "incident-123",
        "fingerprint": "fingerprint-abc",
        "log_connection_id": None,
        "query": "{job=\"api\"}",
        "start": datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc),
        "end": datetime(2026, 8, 6, 10, 1, tzinfo=timezone.utc),
        "app_settings": Settings(env_values={}),
    }

    write_incident_log_evidence(records=[make_normalized_record("old")], **kwargs)
    evidence_path = write_incident_log_evidence(
        records=[make_normalized_record("new")],
        **kwargs,
    )

    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    assert [record["message"] for record in payload["records"]] == ["new"]


@pytest.mark.parametrize(
    "incident_id",
    [
        "",
        ".",
        "..",
        "../incident",
        "incident/child",
        "incident\\child",
        "C:/incident",
        "incident:id",
    ],
)
def test_incident_artifact_dir_rejects_unsafe_incident_ids(tmp_path, incident_id):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(IncidentEvidenceError):
        get_incident_artifact_dir(runtime_paths, incident_id)


def test_incident_artifact_dir_is_rooted_under_runtime_incidents(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    incident_dir = get_incident_artifact_dir(runtime_paths, "incident-123")

    assert incident_dir == (runtime_paths.incidents / "incident-123").resolve()
    assert incident_dir.is_relative_to(runtime_paths.incidents.resolve())


def test_resolve_incident_artifact_path_rejects_nested_file_name(tmp_path):
    incident_dir = tmp_path / "runtime" / "incidents" / "incident-123"

    with pytest.raises(IncidentEvidenceError):
        resolve_incident_artifact_path(incident_dir, "../logs.json")


def test_validate_incident_id_accepts_uuid_like_values():
    assert validate_incident_id("284b7ee2-c727-4f9b-b4d3-81f57df501db") == (
        "284b7ee2-c727-4f9b-b4d3-81f57df501db"
    )


def test_write_incident_log_evidence_serializes_unknown_attribute_values(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    record = make_normalized_record(
        "worker failed",
        attributes={
            "body_parse_format": "json",
            "seen_at": datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc),
            "path": Path("app/main.py"),
        },
    )

    evidence_path = write_incident_log_evidence(
        runtime_paths=runtime_paths,
        incident_id="incident-123",
        fingerprint="fingerprint-abc",
        log_connection_id="loki-123",
        query="{job=\"api\"}",
        start=datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc),
        end=datetime(2026, 8, 6, 10, 1, tzinfo=timezone.utc),
        records=[record],
        app_settings=Settings(env_values={}),
    )

    payload = json.loads(evidence_path.read_text(encoding="utf-8"))
    attributes = payload["records"][0]["attributes"]
    assert attributes["seen_at"] == "2026-08-06T10:00:00Z"
    assert attributes["path"] == "app\\main.py" or attributes["path"] == "app/main.py"
