from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.models import DeliveryRecord, Incident
from app.db import init_db as init_db_module


def create_incident(db_session) -> Incident:
    incident = Incident(
        title="demo-order-service: RuntimeError",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        status="analysis_completed",
        summary="The demo service raised a runtime exception.",
    )
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    return incident


def test_delivery_record_persists_retry_and_idempotency_metadata(db_session):
    incident = create_incident(db_session)
    last_attempt_at = datetime(2026, 8, 19, 12, 0, tzinfo=timezone.utc)
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type="slack",
        provider="slack",
        target="C123456",
        status="sent",
        idempotency_key=f"{incident.id}:slack:{'a' * 64}",
        analysis_output_hash="a" * 64,
        attempt_count=1,
        last_attempt_at=last_attempt_at,
        external_id="12345.678",
        external_url="https://slack.example/archives/C123456/p12345678",
        payload_json='{"text":"Incident analyzed."}',
    )

    db_session.add(record)
    db_session.commit()
    db_session.refresh(record)

    assert record.provider == "slack"
    assert record.idempotency_key == f"{incident.id}:slack:{'a' * 64}"
    assert record.analysis_output_hash == "a" * 64
    assert record.attempt_count == 1
    assert record.last_attempt_at is not None
    assert record.external_id == "12345.678"


def test_delivery_record_defaults_attempt_count_to_zero(db_session):
    incident = create_incident(db_session)
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type="ticket",
        provider="github",
        target="owner/repo",
        status="queued",
    )

    db_session.add(record)
    db_session.commit()
    db_session.refresh(record)

    assert record.attempt_count == 0
    assert record.idempotency_key is None
    assert record.analysis_output_hash is None
    assert record.last_attempt_at is None


def test_delivery_record_idempotency_key_is_unique(db_session):
    incident = create_incident(db_session)
    idempotency_key = f"{incident.id}:ticket:{'b' * 64}"
    first_record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type="ticket",
        provider="github",
        target="owner/repo",
        status="sent",
        idempotency_key=idempotency_key,
        analysis_output_hash="b" * 64,
    )
    duplicate_record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type="ticket",
        provider="github",
        target="owner/repo",
        status="queued",
        idempotency_key=idempotency_key,
        analysis_output_hash="b" * 64,
    )

    db_session.add(first_record)
    db_session.commit()

    db_session.add(duplicate_record)
    with pytest.raises(IntegrityError):
        db_session.commit()


def test_sqlite_delivery_records_migration_adds_retry_metadata_columns(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "old-delivery-records.sqlite3"
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE delivery_records (
                    id VARCHAR(36) PRIMARY KEY,
                    incident_id VARCHAR(36) NOT NULL,
                    delivery_type VARCHAR(50) NOT NULL,
                    target VARCHAR(200) NOT NULL,
                    status VARCHAR(50) NOT NULL DEFAULT 'queued',
                    external_id VARCHAR(200),
                    external_url VARCHAR(1000),
                    payload_json TEXT,
                    error_message TEXT,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )

    monkeypatch.setattr(init_db_module, "engine", engine)

    init_db_module.ensure_sqlite_delivery_records_columns()

    inspector = inspect(engine)
    column_names = {
        column["name"]
        for column in inspector.get_columns("delivery_records")
    }
    index_names = {
        index["name"]
        for index in inspector.get_indexes("delivery_records")
    }

    assert "provider" in column_names
    assert "idempotency_key" in column_names
    assert "analysis_output_hash" in column_names
    assert "attempt_count" in column_names
    assert "last_attempt_at" in column_names
    assert "ix_delivery_records_idempotency_key_unique" in index_names

    engine.dispose()


def test_sqlite_incidents_migration_adds_resolved_at_column(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "old-incidents.sqlite3"
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE incidents (
                    id VARCHAR(36) PRIMARY KEY,
                    title VARCHAR(300) NOT NULL,
                    service_name VARCHAR(200) NOT NULL,
                    environment VARCHAR(100) NOT NULL DEFAULT 'local',
                    severity VARCHAR(50) NOT NULL DEFAULT 'medium',
                    status VARCHAR(50) NOT NULL DEFAULT 'new',
                    fingerprint VARCHAR(256),
                    source_log_connection_id VARCHAR(36),
                    repository_connection_id VARCHAR(36),
                    first_seen_at DATETIME,
                    last_seen_at DATETIME,
                    occurrence_count INTEGER NOT NULL DEFAULT 1,
                    summary TEXT,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )

    monkeypatch.setattr(init_db_module, "engine", engine)

    init_db_module.ensure_sqlite_incidents_resolved_at_column()

    inspector = inspect(engine)
    column_names = {
        column["name"]
        for column in inspector.get_columns("incidents")
    }

    assert "resolved_at" in column_names

    engine.dispose()
