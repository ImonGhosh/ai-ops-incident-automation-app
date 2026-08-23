import pytest

from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.db.models import DeliveryRecord, Incident
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_QUEUED,
    DELIVERY_STATUS_SENT,
    DELIVERY_STATUS_SKIPPED,
    DELIVERY_TYPE_SLACK,
    DELIVERY_TYPE_TICKET,
    DeliveryAttemptRequest,
    build_delivery_idempotency_key,
    compute_analysis_output_hash,
    get_delivery_record_by_idempotency_key,
    prepare_idempotent_delivery_record,
)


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


def build_attempt_request(
    incident: Incident,
    analysis: IncidentAnalysisOutput,
    *,
    delivery_type: str = DELIVERY_TYPE_SLACK,
    status_provider: str = "slack",
    target: str = "C123456",
    force_retry: bool = False,
) -> DeliveryAttemptRequest:
    analysis_hash = compute_analysis_output_hash(analysis)
    return DeliveryAttemptRequest(
        incident=incident,
        analysis=analysis,
        delivery_type=delivery_type,
        provider=status_provider,
        target=target,
        idempotency_key=build_delivery_idempotency_key(
            incident_id=incident.id,
            delivery_type=delivery_type,
            analysis_output_hash=analysis_hash,
        ),
        analysis_output_hash=analysis_hash,
        force_retry=force_retry,
    )


def test_compute_analysis_output_hash_is_stable_and_content_sensitive(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    changed_analysis = analysis.model_copy(
        update={"slack_message": "A different Slack message."}
    )

    assert compute_analysis_output_hash(analysis) == compute_analysis_output_hash(
        build_analysis(incident.id)
    )
    assert compute_analysis_output_hash(analysis) != compute_analysis_output_hash(
        changed_analysis
    )
    assert len(compute_analysis_output_hash(analysis)) == 64


def test_build_delivery_idempotency_key_uses_incident_type_and_analysis_hash():
    key = build_delivery_idempotency_key(
        incident_id="incident-123",
        delivery_type=DELIVERY_TYPE_TICKET,
        analysis_output_hash="a" * 64,
    )

    assert key == f"incident-123:ticket:{'a' * 64}"

    with pytest.raises(ValueError, match="Unsupported"):
        build_delivery_idempotency_key(
            incident_id="incident-123",
            delivery_type="email",
            analysis_output_hash="a" * 64,
        )

    with pytest.raises(ValueError, match="Incident ID"):
        build_delivery_idempotency_key(
            incident_id=" ",
            delivery_type=DELIVERY_TYPE_SLACK,
            analysis_output_hash="a" * 64,
        )


def test_prepare_idempotent_delivery_record_creates_queued_record(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    request = build_attempt_request(incident, analysis)

    decision = prepare_idempotent_delivery_record(
        db_session,
        request,
        payload_json='{"text":"Incident analyzed."}',
    )

    assert decision.should_send is True
    assert decision.reused_existing is False
    assert decision.skipped_reason is None
    assert decision.record.incident_id == incident.id
    assert decision.record.delivery_type == DELIVERY_TYPE_SLACK
    assert decision.record.provider == "slack"
    assert decision.record.target == "C123456"
    assert decision.record.status == DELIVERY_STATUS_QUEUED
    assert decision.record.idempotency_key == request.idempotency_key
    assert decision.record.analysis_output_hash == request.analysis_output_hash
    assert decision.record.payload_json == '{"text":"Incident analyzed."}'


def test_get_delivery_record_by_idempotency_key_returns_existing_record(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    request = build_attempt_request(incident, analysis)
    decision = prepare_idempotent_delivery_record(db_session, request)

    loaded = get_delivery_record_by_idempotency_key(
        db_session,
        request.idempotency_key,
    )

    assert loaded is not None
    assert loaded.id == decision.record.id


def test_prepare_idempotent_delivery_record_skips_already_sent_record(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    request = build_attempt_request(incident, analysis)
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider="slack",
        target="C123456",
        status=DELIVERY_STATUS_SENT,
        idempotency_key=request.idempotency_key,
        analysis_output_hash=request.analysis_output_hash,
        external_id="C123456:1692440000.123456",
        external_url="https://example.slack.com/archives/C123456/p1692440000123456",
        attempt_count=1,
    )
    db_session.add(record)
    db_session.commit()

    decision = prepare_idempotent_delivery_record(db_session, request)

    assert decision.should_send is False
    assert decision.reused_existing is True
    assert decision.record.id == record.id
    assert decision.record.status == DELIVERY_STATUS_SENT
    assert decision.record.external_id == "C123456:1692440000.123456"
    assert decision.skipped_reason == (
        "Delivery already sent for this incident analysis."
    )


def test_prepare_idempotent_delivery_record_allows_force_retry_for_sent_record(
    db_session,
):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    request = build_attempt_request(incident, analysis, force_retry=True)
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider="slack",
        target="C123456",
        status=DELIVERY_STATUS_SENT,
        idempotency_key=request.idempotency_key,
        analysis_output_hash=request.analysis_output_hash,
        external_id="C123456:1692440000.123456",
        attempt_count=1,
    )
    db_session.add(record)
    db_session.commit()

    decision = prepare_idempotent_delivery_record(db_session, request)

    assert decision.should_send is True
    assert decision.reused_existing is True
    assert decision.record.id == record.id
    assert decision.record.status == DELIVERY_STATUS_SENT


def test_prepare_idempotent_delivery_record_reuses_failed_record_for_retry(
    db_session,
):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    request = build_attempt_request(
        incident,
        analysis,
        delivery_type=DELIVERY_TYPE_TICKET,
        status_provider="github",
        target="owner/repo",
    )
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_TICKET,
        provider="github",
        target="owner/repo",
        status=DELIVERY_STATUS_FAILED,
        idempotency_key=request.idempotency_key,
        analysis_output_hash=request.analysis_output_hash,
        error_message="GitHub failed.",
        attempt_count=1,
    )
    db_session.add(record)
    db_session.commit()

    decision = prepare_idempotent_delivery_record(
        db_session,
        request,
        payload_json='{"title":"Incident"}',
    )

    assert decision.should_send is True
    assert decision.reused_existing is True
    assert decision.record.id == record.id
    assert decision.record.status == DELIVERY_STATUS_QUEUED
    assert decision.record.error_message is None
    assert decision.record.payload_json == '{"title":"Incident"}'
    assert decision.record.attempt_count == 1


def test_prepare_idempotent_delivery_record_requeues_skipped_record(db_session):
    incident = create_incident(db_session)
    analysis = build_analysis(incident.id)
    request = build_attempt_request(incident, analysis)
    record = DeliveryRecord(
        incident_id=incident.id,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider="slack",
        target="C123456",
        status=DELIVERY_STATUS_SKIPPED,
        idempotency_key=request.idempotency_key,
        analysis_output_hash=request.analysis_output_hash,
        error_message="Skipped earlier.",
    )
    db_session.add(record)
    db_session.commit()

    decision = prepare_idempotent_delivery_record(db_session, request)

    assert decision.should_send is True
    assert decision.reused_existing is True
    assert decision.record.status == DELIVERY_STATUS_QUEUED
    assert decision.record.error_message is None
