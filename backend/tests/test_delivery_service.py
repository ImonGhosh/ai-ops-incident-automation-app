import pytest

from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.db.models import DeliveryRecord, Incident
from app.schemas.deliveries import SlackIncidentPayload, TicketIncidentPayload
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_RUNNING,
    DELIVERY_STATUS_SENT,
    DELIVERY_STATUS_SKIPPED,
    DELIVERY_TYPE_SLACK,
    DELIVERY_TYPE_TICKET,
    DeliveryAdapterResult,
    DeliveryAttemptRequest,
    DeliveryAttemptResult,
    IncidentDeliveryServiceRequest,
    IncidentDeliveryServiceResult,
    SlackDeliveryAdapter,
    TicketDeliveryAdapter,
    build_incident_delivery_state,
    get_delivery_record,
    list_incident_delivery_records,
    summarize_delivery_record_statuses,
)


def build_incident() -> Incident:
    return Incident(
        id="incident-123",
        title="demo-order-service: RuntimeError",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        status="analysis_completed",
        summary="The demo service raised a runtime exception.",
    )


def build_analysis(incident_id: str = "incident-123") -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id=incident_id,
        summary="The demo service raised a runtime exception.",
        severity="high",
        confidence=0.82,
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


def test_delivery_adapter_result_validates_status_error_consistency():
    sent = DeliveryAdapterResult(
        delivery_type=DELIVERY_TYPE_SLACK,
        status=DELIVERY_STATUS_SENT,
        provider="slack",
        target="C123456",
        external_id="12345.678",
    )
    failed = DeliveryAdapterResult(
        delivery_type=DELIVERY_TYPE_TICKET,
        status=DELIVERY_STATUS_FAILED,
        provider="github",
        target="owner/repo",
        error_message="GitHub rejected the request.",
    )

    assert sent.external_id == "12345.678"
    assert failed.error_message == "GitHub rejected the request."

    with pytest.raises(ValueError, match="must not include an error"):
        DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_SLACK,
            status=DELIVERY_STATUS_SENT,
            provider="slack",
            target="C123456",
            error_message="unexpected",
        )

    with pytest.raises(ValueError, match="must include an error"):
        DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_TICKET,
            status=DELIVERY_STATUS_FAILED,
            provider="github",
            target="owner/repo",
        )


def test_delivery_attempt_request_validates_incident_analysis_match():
    incident = build_incident()
    analysis = build_analysis()

    request = DeliveryAttemptRequest(
        incident=incident,
        analysis=analysis,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider="slack",
        target="C123456",
        idempotency_key="incident-123:slack:hash",
        analysis_output_hash="hash",
    )

    assert request.incident.id == incident.id
    assert request.force_retry is False

    with pytest.raises(ValueError, match="does not match"):
        DeliveryAttemptRequest(
            incident=incident,
            analysis=build_analysis("other-incident"),
            delivery_type=DELIVERY_TYPE_SLACK,
            provider="slack",
            target="C123456",
            idempotency_key="incident-123:slack:hash",
            analysis_output_hash="hash",
        )


def test_delivery_attempt_request_rejects_empty_identity_fields():
    incident = build_incident()
    analysis = build_analysis()

    with pytest.raises(ValueError, match="target"):
        DeliveryAttemptRequest(
            incident=incident,
            analysis=analysis,
            delivery_type=DELIVERY_TYPE_TICKET,
            provider="github",
            target=" ",
            idempotency_key="incident-123:ticket:hash",
            analysis_output_hash="hash",
        )

    with pytest.raises(ValueError, match="provider"):
        DeliveryAttemptRequest(
            incident=incident,
            analysis=analysis,
            delivery_type=DELIVERY_TYPE_TICKET,
            provider=" ",
            target="owner/repo",
            idempotency_key="incident-123:ticket:hash",
            analysis_output_hash="hash",
        )


def test_incident_delivery_service_request_requires_at_least_one_target():
    incident = build_incident()
    analysis = build_analysis()

    request = IncidentDeliveryServiceRequest(
        incident=incident,
        analysis=analysis,
        deliver_slack=True,
        deliver_ticket=False,
    )

    assert request.deliver_slack is True
    assert request.deliver_ticket is False

    with pytest.raises(ValueError, match="At least one"):
        IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_slack=False,
            deliver_ticket=False,
        )


def test_incident_delivery_service_result_summarizes_attempts():
    result = IncidentDeliveryServiceResult(
        incident_id="incident-123",
        attempts=[
            DeliveryAttemptResult(
                delivery_type=DELIVERY_TYPE_SLACK,
                provider="slack",
                target="C123456",
                status=DELIVERY_STATUS_SENT,
                idempotency_key="incident-123:slack:hash",
                analysis_output_hash="hash",
                external_id="12345.678",
            ),
            DeliveryAttemptResult(
                delivery_type=DELIVERY_TYPE_TICKET,
                provider="github",
                target="owner/repo",
                status=DELIVERY_STATUS_SKIPPED,
                idempotency_key="incident-123:ticket:hash",
                analysis_output_hash="hash",
                skipped_reason="Already sent.",
            ),
        ],
    )

    assert result.sent_count == 1
    assert result.failed_count == 0
    assert result.skipped_count == 1
    assert result.overall_status == DELIVERY_STATUS_SENT


def test_incident_delivery_service_result_prioritizes_failed_status():
    result = IncidentDeliveryServiceResult(
        incident_id="incident-123",
        attempts=[
            DeliveryAttemptResult(
                delivery_type=DELIVERY_TYPE_SLACK,
                provider="slack",
                target="C123456",
                status=DELIVERY_STATUS_SENT,
                idempotency_key="incident-123:slack:hash",
                analysis_output_hash="hash",
            ),
            DeliveryAttemptResult(
                delivery_type=DELIVERY_TYPE_TICKET,
                provider="github",
                target="owner/repo",
                status=DELIVERY_STATUS_FAILED,
                idempotency_key="incident-123:ticket:hash",
                analysis_output_hash="hash",
                error_message="Ticket API failed.",
            ),
        ],
    )

    assert result.failed_count == 1
    assert result.overall_status == DELIVERY_STATUS_FAILED


def test_empty_incident_delivery_service_result_has_no_overall_status():
    result = IncidentDeliveryServiceResult(incident_id="incident-123")

    assert result.sent_count == 0
    assert result.failed_count == 0
    assert result.skipped_count == 0
    assert result.overall_status is None


def test_delivery_adapter_protocols_are_structural():
    class FakeSlackAdapter:
        provider_name = "fake-slack"

        def send_message(self, payload: SlackIncidentPayload) -> DeliveryAdapterResult:
            return DeliveryAdapterResult(
                delivery_type=DELIVERY_TYPE_SLACK,
                status=DELIVERY_STATUS_SENT,
                provider=self.provider_name,
                target=payload.channel_id,
                external_id="fake-message-id",
            )

    class FakeTicketAdapter:
        provider_name = "fake-ticket"

        def create_ticket(self, payload: TicketIncidentPayload) -> DeliveryAdapterResult:
            return DeliveryAdapterResult(
                delivery_type=DELIVERY_TYPE_TICKET,
                status=DELIVERY_STATUS_SENT,
                provider=self.provider_name,
                target=payload.target,
                external_id="fake-ticket-id",
            )

    assert isinstance(FakeSlackAdapter(), SlackDeliveryAdapter)
    assert isinstance(FakeTicketAdapter(), TicketDeliveryAdapter)


def test_delivery_record_query_helpers_return_persisted_records(db_session):
    incident = build_incident()
    db_session.add(incident)
    db_session.commit()
    slack_record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider="fake-slack",
        target="C123456",
        status=DELIVERY_STATUS_SENT,
        external_url="https://slack.example/message",
    )
    ticket_record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_TICKET,
        provider="fake-ticket",
        target="owner/repo",
        status=DELIVERY_STATUS_QUEUED,
    )
    db_session.add_all([slack_record, ticket_record])
    db_session.commit()

    records = list_incident_delivery_records(db_session, incident.id)

    assert get_delivery_record(db_session, slack_record.id).id == slack_record.id
    assert {record.id for record in records} == {slack_record.id, ticket_record.id}


def test_build_incident_delivery_state_summarizes_latest_records(db_session):
    incident = build_incident()
    db_session.add(incident)
    db_session.commit()
    records = [
        DeliveryRecord(
            incident_id=incident.id,
            delivery_type=DELIVERY_TYPE_SLACK,
            provider="fake-slack",
            target="C123456",
            status=DELIVERY_STATUS_SENT,
            external_url="https://slack.example/message",
        ),
        DeliveryRecord(
            incident_id=incident.id,
            delivery_type=DELIVERY_TYPE_TICKET,
            provider="fake-ticket",
            target="owner/repo",
            status=DELIVERY_STATUS_FAILED,
            error_message="Ticket API failed.",
        ),
    ]
    db_session.add_all(records)
    db_session.commit()

    state = build_incident_delivery_state(incident.id, records)

    assert state.overall_status == DELIVERY_STATUS_FAILED
    assert state.slack.status == DELIVERY_STATUS_SENT
    assert state.slack.external_url == "https://slack.example/message"
    assert state.ticket.status == DELIVERY_STATUS_FAILED
    assert state.ticket.error_message == "Ticket API failed."


def test_summarize_delivery_record_statuses_prioritizes_active_states():
    queued = DeliveryRecord(
        incident_id="incident-123",
        delivery_type=DELIVERY_TYPE_SLACK,
        target="C123456",
        status=DELIVERY_STATUS_QUEUED,
    )
    running = DeliveryRecord(
        incident_id="incident-123",
        delivery_type=DELIVERY_TYPE_TICKET,
        target="owner/repo",
        status=DELIVERY_STATUS_RUNNING,
    )

    assert summarize_delivery_record_statuses([]) is None
    assert summarize_delivery_record_statuses([queued]) == DELIVERY_STATUS_QUEUED
    assert summarize_delivery_record_statuses([queued, running]) == DELIVERY_STATUS_RUNNING
