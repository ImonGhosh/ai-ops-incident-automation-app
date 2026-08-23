from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.core.config import Settings
from app.db.models import DeliveryRecord, Incident
from app.schemas.deliveries import SlackIncidentPayload, TicketIncidentPayload
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_SENT,
    DELIVERY_STATUS_SKIPPED,
    DELIVERY_TYPE_SLACK,
    DELIVERY_TYPE_TICKET,
    DeliveryAdapterResult,
    DeliveryConfigurationError,
    IncidentDeliveryServiceRequest,
    apply_delivery_adapter_result,
    get_slack_delivery_adapter,
    get_ticket_delivery_adapter,
    mark_delivery_record_running,
    process_incident_delivery,
)


class CountingSlackAdapter:
    provider_name = "counting-slack"

    def __init__(self, result_status: str = DELIVERY_STATUS_SENT) -> None:
        self.result_status = result_status
        self.payloads: list[SlackIncidentPayload] = []

    def send_message(self, payload: SlackIncidentPayload) -> DeliveryAdapterResult:
        self.payloads.append(payload)
        if self.result_status == DELIVERY_STATUS_FAILED:
            return DeliveryAdapterResult(
                delivery_type=DELIVERY_TYPE_SLACK,
                status=DELIVERY_STATUS_FAILED,
                provider=self.provider_name,
                target=payload.channel_id,
                error_message="Slack failed.",
            )
        return DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_SLACK,
            status=DELIVERY_STATUS_SENT,
            provider=self.provider_name,
            target=payload.channel_id,
            external_id="slack-message-1",
            external_url="https://slack.example/message/1",
        )


class CountingTicketAdapter:
    provider_name = "counting-ticket"

    def __init__(self, result_status: str = DELIVERY_STATUS_SENT) -> None:
        self.result_status = result_status
        self.payloads: list[TicketIncidentPayload] = []

    def create_ticket(self, payload: TicketIncidentPayload) -> DeliveryAdapterResult:
        self.payloads.append(payload)
        if self.result_status == DELIVERY_STATUS_FAILED:
            return DeliveryAdapterResult(
                delivery_type=DELIVERY_TYPE_TICKET,
                status=DELIVERY_STATUS_FAILED,
                provider=self.provider_name,
                target=payload.target,
                error_message="Ticket failed.",
            )
        return DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_TICKET,
            status=DELIVERY_STATUS_SENT,
            provider=self.provider_name,
            target=payload.target,
            external_id="ticket-1",
            external_url="https://tickets.example/1",
        )


class ExplodingSlackAdapter:
    provider_name = "exploding-slack"

    def send_message(self, payload: SlackIncidentPayload) -> DeliveryAdapterResult:
        raise RuntimeError("boom")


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


def build_analysis(incident_id: str) -> IncidentAnalysisOutput:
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


def settings_for_delivery(**overrides: str) -> Settings:
    env_values = {
        "SLACK_CHANNEL_ID": "C123456",
        "TICKET_PROVIDER": "github",
        "TICKET_REPOSITORY": "owner/repo",
        **overrides,
    }
    return Settings(env_values=env_values)


def test_process_incident_delivery_sends_slack_and_ticket_and_persists_records(
    db_session,
):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    slack_adapter = CountingSlackAdapter()
    ticket_adapter = CountingTicketAdapter()

    result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
        ),
        settings=settings_for_delivery(),
        dashboard_url="http://127.0.0.1:3000/incidents/incident-123",
        slack_adapter=slack_adapter,
        ticket_adapter=ticket_adapter,
    )

    records = db_session.query(DeliveryRecord).order_by(DeliveryRecord.delivery_type).all()
    slack_record = next(record for record in records if record.delivery_type == "slack")
    ticket_record = next(record for record in records if record.delivery_type == "ticket")

    assert result.incident_id == incident.id
    assert result.sent_count == 2
    assert result.failed_count == 0
    assert len(slack_adapter.payloads) == 1
    assert len(ticket_adapter.payloads) == 1
    assert len(records) == 2
    assert slack_record.status == DELIVERY_STATUS_SENT
    assert slack_record.provider == "counting-slack"
    assert slack_record.target == "C123456"
    assert slack_record.external_id == "slack-message-1"
    assert slack_record.attempt_count == 1
    assert slack_record.last_attempt_at is not None
    assert '"channel_id":"C123456"' in slack_record.payload_json
    assert ticket_record.status == DELIVERY_STATUS_SENT
    assert ticket_record.provider == "counting-ticket"
    assert ticket_record.target == "owner/repo"
    assert ticket_record.external_id == "ticket-1"
    assert ticket_record.attempt_count == 1
    assert ticket_record.last_attempt_at is not None
    assert '"target":"owner/repo"' in ticket_record.payload_json


def test_process_incident_delivery_skips_already_sent_record(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    first_slack_adapter = CountingSlackAdapter()

    first_result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
        ),
        settings=settings_for_delivery(),
        slack_adapter=first_slack_adapter,
    )
    second_slack_adapter = CountingSlackAdapter()
    second_result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
        ),
        settings=settings_for_delivery(),
        slack_adapter=second_slack_adapter,
    )
    record = db_session.query(DeliveryRecord).one()

    assert first_result.sent_count == 1
    assert second_result.skipped_count == 1
    assert second_result.attempts[0].status == DELIVERY_STATUS_SKIPPED
    assert second_result.attempts[0].skipped_reason == (
        "Delivery already sent for this incident analysis."
    )
    assert len(first_slack_adapter.payloads) == 1
    assert len(second_slack_adapter.payloads) == 0
    assert record.status == DELIVERY_STATUS_SENT
    assert record.attempt_count == 1


def test_process_incident_delivery_retries_failed_record_on_second_run(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)

    failed_result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
        ),
        settings=settings_for_delivery(),
        slack_adapter=CountingSlackAdapter(result_status=DELIVERY_STATUS_FAILED),
    )
    sent_result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
        ),
        settings=settings_for_delivery(),
        slack_adapter=CountingSlackAdapter(),
    )
    record = db_session.query(DeliveryRecord).one()

    assert failed_result.failed_count == 1
    assert sent_result.sent_count == 1
    assert record.status == DELIVERY_STATUS_SENT
    assert record.error_message is None
    assert record.external_id == "slack-message-1"
    assert record.attempt_count == 2


def test_process_incident_delivery_keeps_targets_independent_on_partial_failure(
    db_session,
):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)

    result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
        ),
        settings=settings_for_delivery(),
        slack_adapter=CountingSlackAdapter(result_status=DELIVERY_STATUS_FAILED),
        ticket_adapter=CountingTicketAdapter(),
    )
    records = db_session.query(DeliveryRecord).all()
    slack_record = next(record for record in records if record.delivery_type == "slack")
    ticket_record = next(record for record in records if record.delivery_type == "ticket")

    assert result.failed_count == 1
    assert result.sent_count == 1
    assert result.overall_status == DELIVERY_STATUS_FAILED
    assert slack_record.status == DELIVERY_STATUS_FAILED
    assert slack_record.error_message == "Slack failed."
    assert ticket_record.status == DELIVERY_STATUS_SENT
    assert ticket_record.external_id == "ticket-1"


def test_process_incident_delivery_persists_adapter_exception_as_failure(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)

    result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
        ),
        settings=settings_for_delivery(),
        slack_adapter=ExplodingSlackAdapter(),
    )
    record = db_session.query(DeliveryRecord).one()

    assert result.failed_count == 1
    assert record.status == DELIVERY_STATUS_FAILED
    assert record.provider == "exploding-slack"
    assert record.attempt_count == 1
    assert record.error_message is not None
    assert "boom" in record.error_message


def test_force_retry_resends_already_sent_record(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    first_adapter = CountingSlackAdapter()
    second_adapter = CountingSlackAdapter()

    process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
        ),
        settings=settings_for_delivery(),
        slack_adapter=first_adapter,
    )
    result = process_incident_delivery(
        db=db_session,
        request=IncidentDeliveryServiceRequest(
            incident=incident,
            analysis=analysis,
            deliver_ticket=False,
            force_retry=True,
        ),
        settings=settings_for_delivery(),
        slack_adapter=second_adapter,
    )
    record = db_session.query(DeliveryRecord).one()

    assert result.sent_count == 1
    assert len(second_adapter.payloads) == 1
    assert record.status == DELIVERY_STATUS_SENT
    assert record.attempt_count == 2


def test_mark_running_and_apply_result_update_delivery_record(db_session):
    incident = create_incident(db_session)
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider="slack",
        target="C123456",
        status=DELIVERY_STATUS_QUEUED,
    )
    db_session.add(record)
    db_session.commit()

    mark_delivery_record_running(db_session, record)
    assert record.status == "running"
    assert record.attempt_count == 1
    assert record.last_attempt_at is not None

    apply_delivery_adapter_result(
        db_session,
        record,
        DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_SLACK,
            status=DELIVERY_STATUS_SENT,
            provider="slack",
            target="C123456",
            external_id="message-1",
            external_url="https://slack.example/message/1",
        ),
    )

    assert record.status == DELIVERY_STATUS_SENT
    assert record.external_id == "message-1"
    assert record.external_url == "https://slack.example/message/1"


def test_adapter_selection_uses_fake_by_default_and_real_when_configured():
    fake_settings = settings_for_delivery()

    assert get_slack_delivery_adapter(fake_settings).provider_name == "fake-slack"
    assert get_ticket_delivery_adapter(fake_settings).provider_name == "fake-ticket"

    real_slack_settings = settings_for_delivery(
        SLACK_DELIVERY_MODE="real",
        SLACK_BOT_TOKEN="xoxb-secret",
        SLACK_CHANNEL_ID="C123456",
    )
    real_ticket_settings = settings_for_delivery(
        TICKET_DELIVERY_MODE="real",
        TICKET_PROVIDER="github",
        TICKET_API_TOKEN="github_pat_secret",
        TICKET_REPOSITORY="owner/repo",
    )

    assert get_slack_delivery_adapter(real_slack_settings).provider_name == "slack"
    assert get_ticket_delivery_adapter(real_ticket_settings).provider_name == "github"


def test_real_ticket_adapter_selection_rejects_unimplemented_provider():
    settings = settings_for_delivery(
        TICKET_DELIVERY_MODE="real",
        TICKET_PROVIDER="linear",
        TICKET_PROJECT_KEY="OPS",
        TICKET_API_TOKEN="ticket-secret",
    )

    try:
        get_ticket_delivery_adapter(settings)
    except DeliveryConfigurationError as exc:
        assert "linear" in str(exc)
    else:
        raise AssertionError("Expected DeliveryConfigurationError.")
