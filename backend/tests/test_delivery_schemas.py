from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.deliveries import (
    DeliveryRecordResponse,
    DeliveryStateResponse,
    IncidentDeliveryRequest,
    IncidentDeliveryResponse,
    IncidentDeliveryStateResponse,
    SlackIncidentPayload,
    TicketIncidentPayload,
)


def test_slack_incident_payload_accepts_incident_analysis_fields():
    payload = SlackIncidentPayload(
        incident_id="incident-123",
        channel_id="C123456",
        text="demo-order-service raised a high-severity RuntimeError.",
        title="demo-order-service: RuntimeError",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        confidence=0.82,
        summary="The demo service raised a runtime exception.",
        dashboard_url="http://127.0.0.1:8000/incidents/incident-123",
        metadata={"fingerprint": "abc123"},
    )

    assert payload.channel_id == "C123456"
    assert payload.confidence == 0.82
    assert payload.metadata["fingerprint"] == "abc123"


def test_slack_incident_payload_rejects_invalid_confidence():
    with pytest.raises(ValidationError):
        SlackIncidentPayload(
            incident_id="incident-123",
            channel_id="C123456",
            text="Incident analyzed.",
            title="Incident",
            service_name="demo-order-service",
            environment="local",
            severity="high",
            confidence=1.5,
            summary="Summary",
        )


def test_ticket_incident_payload_accepts_supported_provider_and_labels():
    payload = TicketIncidentPayload(
        incident_id="incident-123",
        provider="github",
        target="owner/repo",
        title="demo-order-service RuntimeError",
        body="Investigate the controlled runtime exception route.",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        confidence=0.91,
        labels=["incident", "severity-high"],
        metadata={"analysis_hash": "hash-123"},
    )

    assert payload.provider == "github"
    assert payload.target == "owner/repo"
    assert payload.labels == ["incident", "severity-high"]


def test_ticket_incident_payload_rejects_unsupported_provider():
    with pytest.raises(ValidationError):
        TicketIncidentPayload(
            incident_id="incident-123",
            provider="servicenow",
            target="ops",
            title="Incident",
            body="Detailed analysis.",
            service_name="demo-order-service",
            environment="local",
            severity="medium",
            confidence=0.7,
        )


def test_delivery_record_response_can_validate_orm_record():
    now = datetime(2026, 8, 19, 12, 0, tzinfo=timezone.utc)
    record = SimpleNamespace(
        id="delivery-123",
        incident_id="incident-123",
        delivery_type="slack",
        provider="slack",
        target="C123456",
        status="sent",
        idempotency_key="incident-123:slack:hash-123",
        analysis_output_hash="a" * 64,
        attempt_count=1,
        last_attempt_at=now,
        external_id="12345.678",
        external_url="https://slack.example/archives/C123456/p12345678",
        payload_json='{"text":"Incident analyzed."}',
        error_message=None,
        created_at=now,
        updated_at=now,
    )

    response = DeliveryRecordResponse.model_validate(record)

    assert response.id == "delivery-123"
    assert response.delivery_type == "slack"
    assert response.provider == "slack"
    assert response.status == "sent"
    assert response.attempt_count == 1
    assert response.analysis_output_hash == "a" * 64
    assert response.external_url is not None


def test_delivery_record_response_rejects_unknown_status():
    now = datetime(2026, 8, 19, 12, 0, tzinfo=timezone.utc)

    with pytest.raises(ValidationError):
        DeliveryRecordResponse(
            id="delivery-123",
            incident_id="incident-123",
            delivery_type="slack",
            provider="slack",
            target="C123456",
            status="delivered",
            attempt_count=0,
            created_at=now,
            updated_at=now,
        )


def test_incident_delivery_request_defaults_to_both_targets_without_force_retry():
    request = IncidentDeliveryRequest()

    assert request.deliver_slack is True
    assert request.deliver_ticket is True
    assert request.force_retry is False


def test_incident_delivery_response_groups_records_and_summary_state():
    now = datetime(2026, 8, 19, 12, 0, tzinfo=timezone.utc)
    delivery = DeliveryRecordResponse(
        id="delivery-123",
        incident_id="incident-123",
        delivery_type="ticket",
        provider="github",
        target="owner/repo",
        status="sent",
        idempotency_key="incident-123:ticket:hash-123",
        analysis_output_hash="b" * 64,
        attempt_count=1,
        last_attempt_at=now,
        external_id="42",
        external_url="https://github.com/owner/repo/issues/42",
        payload_json='{"title":"Incident"}',
        created_at=now,
        updated_at=now,
    )
    state = IncidentDeliveryStateResponse(
        incident_id="incident-123",
        overall_status="sent",
        ticket=DeliveryStateResponse(
            delivery_type="ticket",
            status="sent",
            target="owner/repo",
            external_url="https://github.com/owner/repo/issues/42",
        ),
    )

    response = IncidentDeliveryResponse(
        incident_id="incident-123",
        status="sent",
        deliveries=[delivery],
        delivery_state=state,
    )

    assert response.deliveries[0].external_id == "42"
    assert response.delivery_state.ticket is not None
    assert response.delivery_state.ticket.status == "sent"
