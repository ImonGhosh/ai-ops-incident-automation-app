from datetime import datetime, timedelta, timezone
import json

import pytest
from sqlalchemy import select

from app.core.runtime_paths import RuntimePaths
from app.db.models import Incident, Job, LogSourceConnection, RepositoryConnection
from app.logs.loki_client import LokiLogRecord, datetime_to_loki_ns
from app.queue.messages import INCIDENT_ANALYSIS_REQUESTED
from app.queue.sqs_client import QueueSendError
from app.services.incident_detection_service import (
    DETECTION_MODE_QUERY_ONLY,
    DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    detect_loki_incidents,
)
from app.services.job_service import (
    INCIDENT_STATUS_FAILED,
    INCIDENT_STATUS_QUEUED,
    JOB_STATUS_FAILED,
    JOB_TYPE_INCIDENT_ANALYSIS,
)


class FakeLokiClient:
    def __init__(self, records: list[LokiLogRecord]) -> None:
        self.records = records
        self.calls = []

    def query_range(
        self,
        *,
        base_url: str,
        query: str,
        start: datetime,
        end: datetime,
        limit: int | None = None,
        direction: str = "BACKWARD",
    ) -> list[LokiLogRecord]:
        self.calls.append(
            {
                "base_url": base_url,
                "query": query,
                "start": start,
                "end": end,
                "limit": limit,
                "direction": direction,
            }
        )
        return self.records


class FailingQueueService:
    def send_message(self, payload: dict) -> str:
        raise QueueSendError("queue is unavailable")


def create_loki_connection(db_session) -> LogSourceConnection:
    connection = LogSourceConnection(
        name="Grafana Cloud Loki",
        provider="loki",
        base_url="https://logs-prod-000.grafana.net",
        default_query='{app="orders"}',
        environment="prod",
    )
    db_session.add(connection)
    db_session.commit()
    db_session.refresh(connection)
    return connection


def create_repository_connection(db_session) -> RepositoryConnection:
    connection = RepositoryConnection(
        name="orders-api",
        provider="github",
        owner="example",
        repo="orders-api",
        default_branch="main",
    )
    db_session.add(connection)
    db_session.commit()
    db_session.refresh(connection)
    return connection


def make_loki_record(
    line: str,
    *,
    labels: dict[str, str] | None = None,
    timestamp: datetime | None = None,
) -> LokiLogRecord:
    resolved_timestamp = timestamp or datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    timestamp_ns = datetime_to_loki_ns(resolved_timestamp)
    raw_value = [timestamp_ns, line]
    raw_stream = {"stream": labels or {}, "values": [raw_value]}
    return LokiLogRecord(
        labels=labels or {},
        timestamp_ns=timestamp_ns,
        timestamp=resolved_timestamp,
        line=line,
        raw_value=raw_value,
        raw_stream=raw_stream,
    )


def read_evidence(runtime_paths: RuntimePaths, incident_id: str) -> dict:
    path = runtime_paths.incidents / incident_id / "logs.json"
    return json.loads(path.read_text(encoding="utf-8"))


def list_jobs(db_session) -> list[Job]:
    return list(db_session.scalars(select(Job)).all())


def test_detect_loki_incidents_creates_incident_evidence_and_analysis_job(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    repo_connection = create_repository_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    loki_client = FakeLokiClient(
        [
            make_loki_record(
                json.dumps(
                    {
                        "service": "orders",
                        "environment": "prod",
                        "level": "ERROR",
                        "error_type": "TimeoutError",
                        "message": "payment dependency timeout request_id=req-123",
                    }
                ),
                labels={"app": "orders", "namespace": "prod"},
            )
        ]
    )

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=repo_connection.id,
        query='{app="orders"}',
        start=start,
        end=end,
        limit=50,
        loki_client=loki_client,
        queue_service=fake_queue,
    )

    assert result.matched_log_count == 1
    assert result.fingerprint_count == 1
    assert len(result.created_incident_ids) == 1
    assert len(result.analysis_job_ids) == 1
    assert result.updated_incident_ids == []
    assert loki_client.calls[0]["base_url"] == log_connection.base_url
    assert loki_client.calls[0]["limit"] == 50

    incident = db_session.get(Incident, result.created_incident_ids[0])
    assert incident.title == "orders: TimeoutError"
    assert incident.service_name == "orders"
    assert incident.environment == "prod"
    assert incident.severity == "high"
    assert incident.status == INCIDENT_STATUS_QUEUED
    assert incident.source_log_connection_id == log_connection.id
    assert incident.repository_connection_id == repo_connection.id
    assert incident.occurrence_count == 1

    jobs = list_jobs(db_session)
    assert len(jobs) == 1
    assert jobs[0].job_type == JOB_TYPE_INCIDENT_ANALYSIS
    assert jobs[0].sqs_message_id == fake_queue.message_id
    assert fake_queue.messages[0]["event_type"] == INCIDENT_ANALYSIS_REQUESTED
    assert fake_queue.messages[0]["incident_id"] == incident.id

    evidence = read_evidence(runtime_paths, incident.id)
    assert evidence["incident_id"] == incident.id
    assert evidence["source"]["query"] == '{app="orders"}'
    assert evidence["records"][0]["message"] == (
        "payment dependency timeout request_id=req-123"
    )
    assert evidence["records"][0]["raw"]["labels"] == {
        "app": "orders",
        "namespace": "prod",
    }


def test_query_plus_heuristics_filters_non_failure_records(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    loki_client = FakeLokiClient(
        [
            make_loki_record(
                "level=INFO service=orders msg='health check passed'",
                timestamp=start + timedelta(minutes=1),
            ),
            make_loki_record(
                "level=ERROR service=orders msg='database connection failed'",
                timestamp=start + timedelta(minutes=2),
            ),
        ]
    )

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=loki_client,
        queue_service=fake_queue,
        detection_mode=DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    )

    assert result.matched_log_count == 1
    assert result.fingerprint_count == 1
    assert len(result.created_incident_ids) == 1
    incident = db_session.get(Incident, result.created_incident_ids[0])
    assert "database connection failed" in incident.summary


def test_query_plus_heuristics_ignores_request_lifecycle_paths_with_error_words(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    loki_client = FakeLokiClient(
        [
            make_loki_record(
                json.dumps(
                    {
                        "service": "demo-order-service",
                        "environment": "local",
                        "level": "INFO",
                        "logger": "app.middleware.request_context",
                        "message": "Request started",
                        "path": "/api/test-errors/runtime-exception",
                    }
                )
            ),
            make_loki_record(
                json.dumps(
                    {
                        "service": "demo-order-service",
                        "environment": "local",
                        "level": "INFO",
                        "logger": "app.middleware.request_context",
                        "message": "Request completed",
                        "path": "/api/test-errors/runtime-exception",
                    }
                )
            ),
        ]
    )

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{service="demo-order-service", environment="local"}',
        start=start,
        end=end,
        loki_client=loki_client,
        queue_service=fake_queue,
        detection_mode=DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    )

    assert result.matched_log_count == 0
    assert result.fingerprint_count == 0
    assert result.created_incident_ids == []
    assert list(db_session.scalars(select(Incident)).all()) == []
    assert fake_queue.messages == []


def test_query_plus_heuristics_keeps_structured_error_fields_without_error_level(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    loki_client = FakeLokiClient(
        [
            make_loki_record(
                json.dumps(
                    {
                        "service": "orders",
                        "environment": "prod",
                        "level": "INFO",
                        "error_type": "OperationalError",
                        "message": "database connection refused",
                    }
                )
            )
        ]
    )

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=loki_client,
        queue_service=fake_queue,
        detection_mode=DETECTION_MODE_QUERY_PLUS_HEURISTICS,
    )

    assert result.matched_log_count == 1
    assert len(result.created_incident_ids) == 1
    incident = db_session.get(Incident, result.created_incident_ids[0])
    assert incident.title == "orders: OperationalError"


def test_query_only_treats_all_returned_logs_as_incident_evidence(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    loki_client = FakeLokiClient(
        [make_loki_record("level=INFO service=orders msg='health check passed'")]
    )

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=loki_client,
        queue_service=fake_queue,
        detection_mode=DETECTION_MODE_QUERY_ONLY,
    )

    assert result.matched_log_count == 1
    assert len(result.created_incident_ids) == 1
    incident = db_session.get(Incident, result.created_incident_ids[0])
    assert incident.service_name == "orders"
    assert "health check passed" in incident.summary


def test_repeated_same_loki_record_is_idempotent(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    record = make_loki_record(
        "level=ERROR service=orders msg='payment timeout request_id=req-123'"
    )

    first_result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=FakeLokiClient([record]),
        queue_service=fake_queue,
    )
    second_result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=FakeLokiClient([record]),
        queue_service=fake_queue,
    )

    incident = db_session.get(Incident, first_result.created_incident_ids[0])
    assert second_result.created_incident_ids == []
    assert second_result.updated_incident_ids == []
    assert second_result.analysis_job_ids == []
    assert incident.occurrence_count == 1
    assert len(fake_queue.messages) == 1
    assert len(list_jobs(db_session)) == 1


def test_repeated_fingerprint_with_new_loki_record_updates_existing_incident(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    first_record = make_loki_record(
        "level=ERROR service=orders msg='payment timeout request_id=req-123'",
        timestamp=start + timedelta(minutes=1),
    )
    second_record = make_loki_record(
        "level=ERROR service=orders msg='payment timeout request_id=req-999'",
        timestamp=start + timedelta(minutes=2),
    )

    first_result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=FakeLokiClient([first_record]),
        queue_service=fake_queue,
    )
    second_result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=FakeLokiClient([second_record]),
        queue_service=fake_queue,
    )

    incident = db_session.get(Incident, first_result.created_incident_ids[0])
    assert second_result.created_incident_ids == []
    assert second_result.updated_incident_ids == [incident.id]
    assert second_result.analysis_job_ids == []
    assert incident.occurrence_count == 2
    assert incident.last_seen_at.isoformat().startswith("2026-08-06T09:57")
    assert len(fake_queue.messages) == 1


def test_distinct_fingerprints_create_distinct_incidents_and_jobs(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    loki_client = FakeLokiClient(
        [
            make_loki_record("level=ERROR service=orders msg='payment timeout'"),
            make_loki_record("level=ERROR service=inventory msg='stock reservation failed'"),
        ]
    )

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{namespace="prod"}',
        start=start,
        end=end,
        loki_client=loki_client,
        queue_service=fake_queue,
    )

    assert len(result.created_incident_ids) == 2
    assert len(result.analysis_job_ids) == 2
    assert result.fingerprint_count == 2
    assert len(fake_queue.messages) == 2


def test_empty_loki_results_do_not_create_incidents_or_jobs(
    db_session,
    fake_queue,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    result = detect_loki_incidents(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection=log_connection,
        repository_connection_id=None,
        query='{app="orders"}',
        start=start,
        end=end,
        loki_client=FakeLokiClient([]),
        queue_service=fake_queue,
    )

    assert result.created_incident_ids == []
    assert result.updated_incident_ids == []
    assert result.analysis_job_ids == []
    assert result.matched_log_count == 0
    assert list(db_session.scalars(select(Incident)).all()) == []
    assert list_jobs(db_session) == []
    assert fake_queue.messages == []


def test_invalid_detection_mode_raises_value_error(db_session, tmp_path):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="Unsupported detection mode"):
        detect_loki_incidents(
            db=db_session,
            runtime_paths=runtime_paths,
            log_connection=log_connection,
            repository_connection_id=None,
            query='{app="orders"}',
            start=start,
            end=end,
            loki_client=FakeLokiClient([]),
            detection_mode="unknown",
        )


def test_queue_failure_marks_created_job_and_incident_failed(
    db_session,
    tmp_path,
):
    log_connection = create_loki_connection(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    start = datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(QueueSendError, match="queue is unavailable"):
        detect_loki_incidents(
            db=db_session,
            runtime_paths=runtime_paths,
            log_connection=log_connection,
            repository_connection_id=None,
            query='{app="orders"}',
            start=start,
            end=end,
            loki_client=FakeLokiClient(
                [make_loki_record("level=ERROR service=orders msg='payment timeout'")]
            ),
            queue_service=FailingQueueService(),
        )

    incident = db_session.scalars(select(Incident)).one()
    job = db_session.scalars(select(Job)).one()
    assert incident.status == INCIDENT_STATUS_FAILED
    assert job.status == JOB_STATUS_FAILED
    assert job.error_message == "queue is unavailable"
