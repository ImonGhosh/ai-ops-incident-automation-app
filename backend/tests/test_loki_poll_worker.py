from datetime import datetime, timezone
import json

import pytest

from app.core.config import Settings
from app.core.runtime_paths import RuntimePaths
from app.db.models import Incident
from app.logs.loki_client import LokiLogRecord, datetime_to_loki_ns
from app.schemas.connections import GitHubConnectionCreate, LokiConnectionCreate
from app.services.connection_service import create_github_connection, create_loki_connection
from app.workers.loki_poll_worker import (
    LokiPollWorkerError,
    build_poll_window,
    resolve_poll_query,
    run_loki_poll_once,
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


class FakeQueueService:
    def __init__(self) -> None:
        self.messages = []

    def send_message(self, payload: dict) -> str:
        self.messages.append(payload)
        return f"local-{payload['event_type']}-{payload['job_id']}"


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


def test_run_loki_poll_once_uses_default_query_and_detects_incident(
    db_session,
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
    queue_service = FakeQueueService()
    now = datetime(2026, 8, 6, 10, 5, tzinfo=timezone.utc)

    result = run_loki_poll_once(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection_id=log_connection.id,
        repository_connection_id=repository.id,
        lookback_minutes=5,
        limit=25,
        now=now,
        loki_client=loki_client,
        queue_service=queue_service,
    )

    assert result.query == '{app="orders"}'
    assert result.start.isoformat() == "2026-08-06T10:00:00+00:00"
    assert result.end == now
    assert result.detection.created_incident_ids
    assert result.detection.analysis_job_ids
    assert result.to_dict()["matched_log_count"] == 1

    incident = db_session.get(Incident, result.detection.created_incident_ids[0])
    assert incident.repository_connection_id == repository.id
    assert incident.source_log_connection_id == log_connection.id
    assert loki_client.calls[0]["query"] == '{app="orders"}'
    assert loki_client.calls[0]["limit"] == 25
    assert queue_service.messages[0]["event_type"] == "incident.analysis.requested"


def test_run_loki_poll_once_allows_query_override(db_session, tmp_path):
    _, log_connection = create_connections(db_session)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    loki_client = FakeLokiClient(
        [
            make_loki_record(
                "level=ERROR service=inventory msg='stock reservation failed'"
            )
        ]
    )

    result = run_loki_poll_once(
        db=db_session,
        runtime_paths=runtime_paths,
        log_connection_id=log_connection.id,
        query='{app="inventory"}',
        lookback_minutes=5,
        now=datetime(2026, 8, 6, 10, 5, tzinfo=timezone.utc),
        loki_client=loki_client,
        queue_service=FakeQueueService(),
    )

    assert result.query == '{app="inventory"}'
    assert loki_client.calls[0]["query"] == '{app="inventory"}'


def test_run_loki_poll_once_rejects_missing_connections(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    _, log_connection = create_connections(db_session)

    with pytest.raises(LokiPollWorkerError, match="Loki connection was not found"):
        run_loki_poll_once(
            db=db_session,
            runtime_paths=runtime_paths,
            log_connection_id="missing-loki",
        )

    with pytest.raises(LokiPollWorkerError, match="Repository connection was not found"):
        run_loki_poll_once(
            db=db_session,
            runtime_paths=runtime_paths,
            log_connection_id=log_connection.id,
            repository_connection_id="missing-repo",
        )


def test_resolve_poll_query_rejects_empty_query():
    assert resolve_poll_query(None, '{app="orders"}') == '{app="orders"}'
    assert resolve_poll_query('{app="inventory"}', '{app="orders"}') == (
        '{app="inventory"}'
    )

    with pytest.raises(LokiPollWorkerError, match="query is required"):
        resolve_poll_query("  ", "")


def test_build_poll_window_uses_default_lookback_and_validates_bounds():
    app_settings = Settings(
        {
            "LOKI_DEFAULT_LOOKBACK_MINUTES": "5",
            "LOKI_MAX_QUERY_WINDOW_MINUTES": "15",
            "LOKI_DEFAULT_LIMIT": "100",
            "LOKI_MAX_LIMIT": "1000",
        }
    )
    now = datetime(2026, 8, 6, 10, 5, tzinfo=timezone.utc)

    start, end = build_poll_window(
        now=now,
        lookback_minutes=None,
        app_settings=app_settings,
    )

    assert start.isoformat() == "2026-08-06T10:00:00+00:00"
    assert end == now

    with pytest.raises(LokiPollWorkerError, match="greater than 0"):
        build_poll_window(now=now, lookback_minutes=0, app_settings=app_settings)

    with pytest.raises(LokiPollWorkerError, match="exceeds 15 minutes"):
        build_poll_window(now=now, lookback_minutes=16, app_settings=app_settings)
