from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Callable, Protocol, runtime_checkable

from app.agents.models import IncidentAnalysisOutput
from app.core.config import Settings
from app.db.models import DeliveryRecord, Incident
from app.schemas.deliveries import (
    DeliveryStateResponse,
    DeliveryStatus,
    DeliveryType,
    IncidentDeliveryStateResponse,
    SlackIncidentPayload,
    TicketIncidentPayload,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


DELIVERY_TYPE_SLACK = "slack"
DELIVERY_TYPE_TICKET = "ticket"

DELIVERY_STATUS_QUEUED = "queued"
DELIVERY_STATUS_RUNNING = "running"
DELIVERY_STATUS_SENT = "sent"
DELIVERY_STATUS_FAILED = "failed"
DELIVERY_STATUS_SKIPPED = "skipped"

DELIVERY_TERMINAL_STATUSES = {
    DELIVERY_STATUS_SENT,
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_SKIPPED,
}


class DeliveryServiceError(ValueError):
    """Raised when incident delivery cannot be prepared or executed."""


class DeliveryConfigurationError(DeliveryServiceError):
    """Raised when a delivery adapter is missing required configuration."""


class DeliveryAdapterError(DeliveryServiceError):
    """Raised when a delivery adapter cannot complete an external operation."""


class DeliveryIdempotencyError(DeliveryServiceError):
    """Raised when delivery idempotency state cannot be persisted."""


@dataclass(frozen=True)
class DeliveryAdapterResult:
    delivery_type: DeliveryType
    status: DeliveryStatus
    provider: str
    target: str
    external_id: str | None = None
    external_url: str | None = None
    error_message: str | None = None

    def __post_init__(self) -> None:
        if self.status == DELIVERY_STATUS_SENT and self.error_message:
            raise ValueError("Sent delivery results must not include an error message.")
        if self.status == DELIVERY_STATUS_FAILED and not self.error_message:
            raise ValueError("Failed delivery results must include an error message.")


@dataclass(frozen=True)
class DeliveryAttemptRequest:
    incident: Incident
    analysis: IncidentAnalysisOutput
    delivery_type: DeliveryType
    target: str
    provider: str
    idempotency_key: str
    analysis_output_hash: str
    force_retry: bool = False

    def __post_init__(self) -> None:
        if self.delivery_type not in {DELIVERY_TYPE_SLACK, DELIVERY_TYPE_TICKET}:
            raise ValueError(f"Unsupported delivery type: {self.delivery_type}")
        if not self.target.strip():
            raise ValueError("Delivery target must not be empty.")
        if not self.provider.strip():
            raise ValueError("Delivery provider must not be empty.")
        if not self.idempotency_key.strip():
            raise ValueError("Delivery idempotency key must not be empty.")
        if not self.analysis_output_hash.strip():
            raise ValueError("Analysis output hash must not be empty.")
        self.analysis.validate_incident_id(self.incident.id)


@dataclass(frozen=True)
class DeliveryRecordDecision:
    record: DeliveryRecord
    should_send: bool
    reused_existing: bool
    skipped_reason: str | None = None


@dataclass(frozen=True)
class IncidentDeliveryServiceRequest:
    incident: Incident
    analysis: IncidentAnalysisOutput
    deliver_slack: bool = True
    deliver_ticket: bool = True
    force_retry: bool = False

    def __post_init__(self) -> None:
        if not self.deliver_slack and not self.deliver_ticket:
            raise ValueError("At least one delivery target must be enabled.")
        self.analysis.validate_incident_id(self.incident.id)


@dataclass(frozen=True)
class DeliveryAttemptResult:
    delivery_type: DeliveryType
    provider: str
    target: str
    status: DeliveryStatus
    idempotency_key: str
    analysis_output_hash: str
    external_id: str | None = None
    external_url: str | None = None
    error_message: str | None = None
    skipped_reason: str | None = None

    @property
    def was_sent(self) -> bool:
        return self.status == DELIVERY_STATUS_SENT

    @property
    def failed(self) -> bool:
        return self.status == DELIVERY_STATUS_FAILED

    @property
    def skipped(self) -> bool:
        return self.status == DELIVERY_STATUS_SKIPPED


@dataclass(frozen=True)
class IncidentDeliveryServiceResult:
    incident_id: str
    attempts: list[DeliveryAttemptResult] = field(default_factory=list)

    @property
    def sent_count(self) -> int:
        return sum(1 for attempt in self.attempts if attempt.was_sent)

    @property
    def failed_count(self) -> int:
        return sum(1 for attempt in self.attempts if attempt.failed)

    @property
    def skipped_count(self) -> int:
        return sum(1 for attempt in self.attempts if attempt.skipped)

    @property
    def overall_status(self) -> DeliveryStatus | None:
        if not self.attempts:
            return None
        if self.failed_count:
            return DELIVERY_STATUS_FAILED
        if self.sent_count:
            return DELIVERY_STATUS_SENT
        if self.skipped_count == len(self.attempts):
            return DELIVERY_STATUS_SKIPPED
        return DELIVERY_STATUS_RUNNING


@runtime_checkable
class SlackDeliveryAdapter(Protocol):
    provider_name: str

    def send_message(
        self,
        payload: SlackIncidentPayload,
    ) -> DeliveryAdapterResult:
        """Send an incident notification to Slack."""


@runtime_checkable
class TicketDeliveryAdapter(Protocol):
    provider_name: str

    def create_ticket(
        self,
        payload: TicketIncidentPayload,
    ) -> DeliveryAdapterResult:
        """Create an incident ticket in the configured ticket provider."""


def process_incident_delivery(
    *,
    db: Session,
    request: IncidentDeliveryServiceRequest,
    settings: Settings,
    dashboard_url: str | None = None,
    slack_adapter: SlackDeliveryAdapter | None = None,
    ticket_adapter: TicketDeliveryAdapter | None = None,
) -> IncidentDeliveryServiceResult:
    attempts: list[DeliveryAttemptResult] = []

    if request.deliver_slack:
        resolved_slack_adapter = slack_adapter or get_slack_delivery_adapter(settings)
        attempts.append(
            deliver_slack_analysis(
                db=db,
                incident=request.incident,
                analysis=request.analysis,
                settings=settings,
                adapter=resolved_slack_adapter,
                dashboard_url=dashboard_url,
                force_retry=request.force_retry,
            )
        )

    if request.deliver_ticket:
        resolved_ticket_adapter = ticket_adapter or get_ticket_delivery_adapter(settings)
        attempts.append(
            deliver_ticket_analysis(
                db=db,
                incident=request.incident,
                analysis=request.analysis,
                settings=settings,
                adapter=resolved_ticket_adapter,
                dashboard_url=dashboard_url,
                force_retry=request.force_retry,
            )
        )

    return IncidentDeliveryServiceResult(
        incident_id=request.incident.id,
        attempts=attempts,
    )


def get_delivery_record(db: Session, delivery_id: str) -> DeliveryRecord | None:
    return db.get(DeliveryRecord, delivery_id)


def list_incident_delivery_records(
    db: Session,
    incident_id: str,
) -> list[DeliveryRecord]:
    statement = (
        select(DeliveryRecord)
        .where(DeliveryRecord.incident_id == incident_id)
        .order_by(DeliveryRecord.created_at.asc(), DeliveryRecord.id.asc())
    )
    return list(db.scalars(statement).all())


def build_incident_delivery_state(
    incident_id: str,
    delivery_records: list[DeliveryRecord],
) -> IncidentDeliveryStateResponse:
    latest_by_type: dict[str, DeliveryRecord] = {}
    for record in delivery_records:
        latest_by_type[record.delivery_type] = record

    return IncidentDeliveryStateResponse(
        incident_id=incident_id,
        overall_status=summarize_delivery_record_statuses(delivery_records),
        slack=delivery_state_from_record(latest_by_type.get(DELIVERY_TYPE_SLACK)),
        ticket=delivery_state_from_record(latest_by_type.get(DELIVERY_TYPE_TICKET)),
    )


def delivery_state_from_record(
    record: DeliveryRecord | None,
) -> DeliveryStateResponse | None:
    if record is None:
        return None
    return DeliveryStateResponse(
        delivery_type=record.delivery_type,
        status=record.status,
        target=record.target,
        external_url=record.external_url,
        error_message=record.error_message,
    )


def summarize_delivery_record_statuses(
    delivery_records: list[DeliveryRecord],
) -> DeliveryStatus | None:
    if not delivery_records:
        return None

    statuses = {record.status for record in delivery_records}
    if DELIVERY_STATUS_FAILED in statuses:
        return DELIVERY_STATUS_FAILED
    if DELIVERY_STATUS_RUNNING in statuses:
        return DELIVERY_STATUS_RUNNING
    if DELIVERY_STATUS_QUEUED in statuses:
        return DELIVERY_STATUS_QUEUED
    if DELIVERY_STATUS_SENT in statuses:
        return DELIVERY_STATUS_SENT
    if statuses == {DELIVERY_STATUS_SKIPPED}:
        return DELIVERY_STATUS_SKIPPED
    return None


def deliver_slack_analysis(
    *,
    db: Session,
    incident: Incident,
    analysis: IncidentAnalysisOutput,
    settings: Settings,
    adapter: SlackDeliveryAdapter,
    dashboard_url: str | None = None,
    force_retry: bool = False,
) -> DeliveryAttemptResult:
    from app.services.delivery_payloads import build_slack_incident_payload

    payload = build_slack_incident_payload(
        incident=incident,
        analysis=analysis,
        settings=settings,
        dashboard_url=dashboard_url,
    )
    analysis_output_hash = compute_analysis_output_hash(analysis)
    request = DeliveryAttemptRequest(
        incident=incident,
        analysis=analysis,
        delivery_type=DELIVERY_TYPE_SLACK,
        provider=adapter.provider_name,
        target=payload.channel_id,
        idempotency_key=build_delivery_idempotency_key(
            incident_id=incident.id,
            delivery_type=DELIVERY_TYPE_SLACK,
            analysis_output_hash=analysis_output_hash,
        ),
        analysis_output_hash=analysis_output_hash,
        force_retry=force_retry,
    )
    return execute_idempotent_delivery_attempt(
        db=db,
        request=request,
        payload=payload,
        send=lambda: adapter.send_message(payload),
    )


def deliver_ticket_analysis(
    *,
    db: Session,
    incident: Incident,
    analysis: IncidentAnalysisOutput,
    settings: Settings,
    adapter: TicketDeliveryAdapter,
    dashboard_url: str | None = None,
    force_retry: bool = False,
) -> DeliveryAttemptResult:
    from app.services.delivery_payloads import build_ticket_incident_payload

    payload = build_ticket_incident_payload(
        incident=incident,
        analysis=analysis,
        settings=settings,
        dashboard_url=dashboard_url,
    )
    analysis_output_hash = compute_analysis_output_hash(analysis)
    request = DeliveryAttemptRequest(
        incident=incident,
        analysis=analysis,
        delivery_type=DELIVERY_TYPE_TICKET,
        provider=adapter.provider_name,
        target=payload.target,
        idempotency_key=build_delivery_idempotency_key(
            incident_id=incident.id,
            delivery_type=DELIVERY_TYPE_TICKET,
            analysis_output_hash=analysis_output_hash,
        ),
        analysis_output_hash=analysis_output_hash,
        force_retry=force_retry,
    )
    return execute_idempotent_delivery_attempt(
        db=db,
        request=request,
        payload=payload,
        send=lambda: adapter.create_ticket(payload),
    )


def execute_idempotent_delivery_attempt(
    *,
    db: Session,
    request: DeliveryAttemptRequest,
    payload: SlackIncidentPayload | TicketIncidentPayload,
    send: Callable[[], DeliveryAdapterResult],
) -> DeliveryAttemptResult:
    decision = prepare_idempotent_delivery_record(
        db,
        request,
        payload_json=serialize_delivery_payload(payload),
    )
    if not decision.should_send:
        return delivery_attempt_result_from_record(
            decision.record,
            skipped_reason=decision.skipped_reason,
        )

    mark_delivery_record_running(db, decision.record)
    try:
        adapter_result = send()
    except Exception as exc:
        adapter_result = DeliveryAdapterResult(
            delivery_type=request.delivery_type,
            status=DELIVERY_STATUS_FAILED,
            provider=request.provider,
            target=request.target,
            error_message=f"Delivery adapter raised an exception: {exc}",
        )

    record = apply_delivery_adapter_result(
        db,
        decision.record,
        adapter_result,
    )
    return delivery_attempt_result_from_record(record)


def get_slack_delivery_adapter(settings: Settings) -> SlackDeliveryAdapter:
    from app.services.delivery_adapters import (
        FakeSlackDeliveryAdapter,
        SlackApiDeliveryAdapter,
    )

    if settings.slack_delivery_mode == "real":
        return SlackApiDeliveryAdapter.from_settings(settings)
    return FakeSlackDeliveryAdapter()


def get_ticket_delivery_adapter(settings: Settings) -> TicketDeliveryAdapter:
    from app.services.delivery_adapters import (
        FakeTicketDeliveryAdapter,
        GitHubIssuesDeliveryAdapter,
    )

    if settings.ticket_delivery_mode != "real":
        return FakeTicketDeliveryAdapter()
    if settings.ticket_provider == "github":
        return GitHubIssuesDeliveryAdapter.from_settings(settings)
    raise DeliveryConfigurationError(
        f"Real ticket delivery is not implemented for provider: "
        f"{settings.ticket_provider}"
    )


def compute_analysis_output_hash(analysis: IncidentAnalysisOutput) -> str:
    payload = analysis.model_dump(mode="json")
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def serialize_delivery_payload(
    payload: SlackIncidentPayload | TicketIncidentPayload,
) -> str:
    return json.dumps(
        payload.model_dump(mode="json"),
        separators=(",", ":"),
        sort_keys=True,
    )


def build_delivery_idempotency_key(
    *,
    incident_id: str,
    delivery_type: DeliveryType,
    analysis_output_hash: str,
) -> str:
    if delivery_type not in {DELIVERY_TYPE_SLACK, DELIVERY_TYPE_TICKET}:
        raise ValueError(f"Unsupported delivery type: {delivery_type}")
    if not incident_id.strip():
        raise ValueError("Incident ID must not be empty.")
    if not analysis_output_hash.strip():
        raise ValueError("Analysis output hash must not be empty.")
    return f"{incident_id}:{delivery_type}:{analysis_output_hash}"


def get_delivery_record_by_idempotency_key(
    db: Session,
    idempotency_key: str,
) -> DeliveryRecord | None:
    statement = (
        select(DeliveryRecord)
        .where(DeliveryRecord.idempotency_key == idempotency_key)
        .limit(1)
    )
    return db.scalars(statement).first()


def prepare_idempotent_delivery_record(
    db: Session,
    request: DeliveryAttemptRequest,
    *,
    payload_json: str | None = None,
) -> DeliveryRecordDecision:
    existing_record = get_delivery_record_by_idempotency_key(
        db,
        request.idempotency_key,
    )
    if existing_record is not None:
        return prepare_existing_delivery_record(
            db,
            existing_record,
            request,
            payload_json=payload_json,
        )

    record = DeliveryRecord(
        incident_id=request.incident.id,
        delivery_type=request.delivery_type,
        provider=request.provider,
        target=request.target,
        status=DELIVERY_STATUS_QUEUED,
        idempotency_key=request.idempotency_key,
        analysis_output_hash=request.analysis_output_hash,
        payload_json=payload_json,
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raced_record = get_delivery_record_by_idempotency_key(
            db,
            request.idempotency_key,
        )
        if raced_record is None:
            raise DeliveryIdempotencyError(
                "Delivery idempotency conflict occurred, but no existing "
                "delivery record could be loaded."
            ) from exc
        return prepare_existing_delivery_record(
            db,
            raced_record,
            request,
            payload_json=payload_json,
        )
    db.refresh(record)
    return DeliveryRecordDecision(
        record=record,
        should_send=True,
        reused_existing=False,
    )


def prepare_existing_delivery_record(
    db: Session,
    record: DeliveryRecord,
    request: DeliveryAttemptRequest,
    *,
    payload_json: str | None = None,
) -> DeliveryRecordDecision:
    if record.status == DELIVERY_STATUS_SENT and not request.force_retry:
        return DeliveryRecordDecision(
            record=record,
            should_send=False,
            reused_existing=True,
            skipped_reason="Delivery already sent for this incident analysis.",
        )

    record.provider = request.provider
    record.target = request.target
    record.analysis_output_hash = request.analysis_output_hash
    if payload_json is not None:
        record.payload_json = payload_json
    if record.status in {DELIVERY_STATUS_FAILED, DELIVERY_STATUS_SKIPPED}:
        record.status = DELIVERY_STATUS_QUEUED
        record.error_message = None
    db.add(record)
    db.commit()
    db.refresh(record)
    return DeliveryRecordDecision(
        record=record,
        should_send=True,
        reused_existing=True,
    )


def mark_delivery_record_running(
    db: Session,
    record: DeliveryRecord,
) -> DeliveryRecord:
    record.status = DELIVERY_STATUS_RUNNING
    record.attempt_count += 1
    record.last_attempt_at = utc_now()
    record.error_message = None
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def apply_delivery_adapter_result(
    db: Session,
    record: DeliveryRecord,
    result: DeliveryAdapterResult,
) -> DeliveryRecord:
    record.delivery_type = result.delivery_type
    record.provider = result.provider
    record.target = result.target
    record.status = result.status
    record.external_id = result.external_id
    record.external_url = result.external_url
    record.error_message = result.error_message
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def delivery_attempt_result_from_record(
    record: DeliveryRecord,
    *,
    skipped_reason: str | None = None,
) -> DeliveryAttemptResult:
    return DeliveryAttemptResult(
        delivery_type=record.delivery_type,
        provider=record.provider or "",
        target=record.target,
        status=DELIVERY_STATUS_SKIPPED if skipped_reason else record.status,
        idempotency_key=record.idempotency_key or "",
        analysis_output_hash=record.analysis_output_hash or "",
        external_id=record.external_id,
        external_url=record.external_url,
        error_message=record.error_message,
        skipped_reason=skipped_reason,
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
