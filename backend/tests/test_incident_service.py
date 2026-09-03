import pytest
from pydantic import ValidationError

from app.db.models import DeliveryRecord
from app.schemas.incidents import ManualIncidentTriggerRequest
from app.services.incident_service import (
    create_manual_incident,
    get_incident_response,
    list_incident_responses,
    resolve_incident,
)
from app.services.job_service import INCIDENT_STATUS_ANALYSIS_COMPLETED


def create_analyzed_incident(db_session):
    incident = create_manual_incident(
        db_session,
        ManualIncidentTriggerRequest(
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            severity="high",
            summary="Runtime error detected.",
        ),
    )
    incident.status = INCIDENT_STATUS_ANALYSIS_COMPLETED
    db_session.add(incident)
    db_session.commit()
    db_session.refresh(incident)
    return incident


def test_create_manual_incident_normalizes_severity(db_session):
    incident = create_manual_incident(
        db_session,
        ManualIncidentTriggerRequest(
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            severity=" HIGH ",
            summary="Runtime error detected.",
        ),
    )

    assert incident.severity == "high"


def test_manual_incident_rejects_unknown_severity():
    with pytest.raises(ValidationError, match="severity must be one of"):
        ManualIncidentTriggerRequest(
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            severity="warning",
        )


def test_resolve_incident_sets_resolved_at(db_session):
    incident = create_analyzed_incident(db_session)

    resolved = resolve_incident(db_session, incident)

    assert resolved.resolved_at is not None
    response = get_incident_response(db_session, incident.id)
    assert response.resolved_at == resolved.resolved_at


def test_get_incident_response_includes_delivery_state_and_links(db_session):
    incident = create_analyzed_incident(db_session)
    db_session.add_all(
        [
            DeliveryRecord(
                incident_id=incident.id,
                delivery_type="slack",
                provider="fake-slack",
                target="C123456",
                status="sent",
                external_url="https://slack.example/archives/C123456/p123",
            ),
            DeliveryRecord(
                incident_id=incident.id,
                delivery_type="ticket",
                provider="github",
                target="owner/repo",
                status="failed",
                error_message="GitHub API failed.",
            ),
        ]
    )
    db_session.commit()

    response = get_incident_response(db_session, incident.id)

    assert response.id == incident.id
    assert response.delivery_state.overall_status == "failed"
    assert response.delivery_state.slack.status == "sent"
    assert response.delivery_state.slack.external_url == (
        "https://slack.example/archives/C123456/p123"
    )
    assert response.delivery_state.ticket.status == "failed"
    assert response.delivery_state.ticket.error_message == "GitHub API failed."


def test_list_incident_responses_include_delivery_state(db_session):
    incident = create_analyzed_incident(db_session)
    db_session.add(
        DeliveryRecord(
            incident_id=incident.id,
            delivery_type="ticket",
            provider="github",
            target="owner/repo",
            status="sent",
            external_url="https://github.com/owner/repo/issues/42",
        )
    )
    db_session.commit()

    responses = list_incident_responses(db_session)

    assert [response.id for response in responses] == [incident.id]
    assert responses[0].delivery_state.overall_status == "sent"
    assert responses[0].delivery_state.ticket.external_url == (
        "https://github.com/owner/repo/issues/42"
    )


def test_incident_response_without_delivery_records_has_empty_delivery_state(
    db_session,
):
    incident = create_analyzed_incident(db_session)

    response = get_incident_response(db_session, incident.id)

    assert response.delivery_state.incident_id == incident.id
    assert response.delivery_state.overall_status is None
    assert response.delivery_state.slack is None
    assert response.delivery_state.ticket is None
