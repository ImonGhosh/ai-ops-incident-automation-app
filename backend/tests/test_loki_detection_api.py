from datetime import datetime, timezone
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.routes.incidents import detect_loki_incidents_endpoint
from app.core.runtime_paths import RuntimePaths
from app.db.models import Incident, Job
from app.logs.loki_client import (
    LokiConnectionError,
    LokiLogRecord,
    datetime_to_loki_ns,
)
from app.queue.sqs_client import QueueSendError
from app.schemas.connections import GitHubConnectionCreate, LokiConnectionCreate
from app.schemas.incident_detection import LokiIncidentDetectionRequest
from app.services.connection_service import create_github_connection, create_loki_connection
from app.services.job_service import INCIDENT_STATUS_FAILED, JOB_STATUS_FAILED


class FakeLokiClient:
    def __init__(
        self,
        records: list[LokiLogRecord] | None = None,
        exc: Exception | None = None,
    ) -> None:
        self.records = records or []
        self.exc = exc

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
        if self.exc is not None:
            raise self.exc
        return self.records


class FailingQueueService:
    def send_message(self, payload: dict) -> str:
        raise QueueSendError("queue is unavailable")


def make_loki_record(
    line: str,
    *,
    labels: dict[str, str] | None = None,
    timestamp: datetime | None = None,
) -> LokiLogRecord:
    resolved_timestamp = timestamp or datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    timestamp_ns = datetime_to_loki_ns(resolved_timestamp)
    raw_value = [timestamp_ns, line]
    return LokiLogRecord(
        labels=labels or {},
        timestamp_ns=timestamp_ns,
        timestamp=resolved_timestamp,
        line=line,
        raw_value=raw_value,
        raw_stream={"stream": labels or {}, "values": [raw_value]},
    )


def create_connections(db_session):
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )
    log_connection = create_loki_connection(
        db_session,
        LokiConnectionCreate(
            name="Grafana Cloud Loki",
            base_url="https://logs-prod-000.grafana.net",
            default_query='{app="orders"}',
            environment="prod",
        ),
    )
    return repository, log_connection


def make_detection_payload(
    log_connection_id: str,
    *,
    repository_connection_id: str | None = None,
    detection_mode: str = "query_only",
) -> LokiIncidentDetectionRequest:
    return LokiIncidentDetectionRequest(
        log_connection_id=log_connection_id,
        repository_connection_id=repository_connection_id,
        query='{app="orders"}',
        start=datetime(2026, 8, 6, 9, 55, tzinfo=timezone.utc),
        end=datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc),
        limit=100,
        detection_mode=detection_mode,
    )


def test_loki_detection_endpoint_creates_incident_and_returns_summary(
    db_session,
    fake_queue,
    tmp_path,
):
    repository, log_connection = create_connections(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    loki_client = FakeLokiClient(
        [
            make_loki_record(
                json.dumps(
                    {
                        "service": "orders",
                        "environment": "prod",
                        "level": "ERROR",
                        "message": "payment dependency timeout",
                    }
                ),
                labels={"app": "orders"},
            )
        ]
    )

    response = detect_loki_incidents_endpoint(
        make_detection_payload(
            log_connection.id,
            repository_connection_id=repository.id,
        ),
        db=db_session,
        runtime_paths=runtime_paths,
        queue_service=fake_queue,
        loki_client=loki_client,
    )

    assert response.matched_log_count == 1
    assert response.fingerprint_count == 1
    assert len(response.created_incident_ids) == 1
    assert response.updated_incident_ids == []
    assert len(response.analysis_job_ids) == 1

    incident = db_session.get(Incident, response.created_incident_ids[0])
    job = db_session.get(Job, response.analysis_job_ids[0])
    assert incident.repository_connection_id == repository.id
    assert incident.source_log_connection_id == log_connection.id
    assert incident.service_name == "orders"
    assert job.sqs_message_id == fake_queue.message_id


def test_loki_detection_endpoint_returns_404_for_missing_connections(
    db_session,
    fake_queue,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(HTTPException) as missing_loki:
        detect_loki_incidents_endpoint(
            make_detection_payload("missing-loki"),
            db=db_session,
            runtime_paths=runtime_paths,
            queue_service=fake_queue,
            loki_client=FakeLokiClient(),
        )

    _, log_connection = create_connections(db_session)
    with pytest.raises(HTTPException) as missing_repo:
        detect_loki_incidents_endpoint(
            make_detection_payload(
                log_connection.id,
                repository_connection_id="missing-repo",
            ),
            db=db_session,
            runtime_paths=runtime_paths,
            queue_service=fake_queue,
            loki_client=FakeLokiClient(),
        )

    assert missing_loki.value.status_code == 404
    assert missing_loki.value.detail["message"] == "Loki connection was not found."
    assert missing_repo.value.status_code == 404
    assert missing_repo.value.detail["message"] == "Repository connection was not found."


def test_loki_detection_endpoint_returns_400_for_invalid_detection_request(
    db_session,
    fake_queue,
    tmp_path,
):
    _, log_connection = create_connections(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(HTTPException) as error:
        detect_loki_incidents_endpoint(
            make_detection_payload(log_connection.id, detection_mode="unknown"),
            db=db_session,
            runtime_paths=runtime_paths,
            queue_service=fake_queue,
            loki_client=FakeLokiClient(
                [make_loki_record("level=ERROR service=orders msg='payment timeout'")]
            ),
        )

    assert error.value.status_code == 400
    assert error.value.detail["code"] == "invalid_loki_detection_request"


def test_loki_detection_endpoint_returns_502_for_loki_failures(
    db_session,
    fake_queue,
    tmp_path,
):
    _, log_connection = create_connections(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(HTTPException) as error:
        detect_loki_incidents_endpoint(
            make_detection_payload(log_connection.id),
            db=db_session,
            runtime_paths=runtime_paths,
            queue_service=fake_queue,
            loki_client=FakeLokiClient(exc=LokiConnectionError("Could not connect")),
        )

    assert error.value.status_code == 502
    assert error.value.detail == {
        "code": "loki_query_failed",
        "message": "Could not connect",
    }


def test_loki_detection_endpoint_returns_503_when_queue_send_fails(
    db_session,
    tmp_path,
):
    _, log_connection = create_connections(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(HTTPException) as error:
        detect_loki_incidents_endpoint(
            make_detection_payload(log_connection.id),
            db=db_session,
            runtime_paths=runtime_paths,
            queue_service=FailingQueueService(),
            loki_client=FakeLokiClient(
                [make_loki_record("level=ERROR service=orders msg='payment timeout'")]
            ),
        )

    incident = db_session.scalars(select(Incident)).one()
    job = db_session.scalars(select(Job)).one()
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "queue_send_failed"
    assert incident.status == INCIDENT_STATUS_FAILED
    assert job.status == JOB_STATUS_FAILED
