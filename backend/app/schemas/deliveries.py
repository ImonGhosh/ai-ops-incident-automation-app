from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import OrmModel


DeliveryType = Literal["slack", "ticket"]
DeliveryStatus = Literal["queued", "running", "sent", "failed", "skipped"]
TicketProvider = Literal["github", "jira", "linear"]


class DeliveryTarget(OrmModel):
    delivery_type: DeliveryType
    target: str = Field(min_length=1, max_length=200)


class SlackIncidentPayload(OrmModel):
    incident_id: str = Field(min_length=1, max_length=36)
    channel_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=300)
    service_name: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    severity: str = Field(min_length=1, max_length=50)
    confidence: float = Field(ge=0.0, le=1.0)
    summary: str = Field(min_length=1)
    dashboard_url: str | None = Field(default=None, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class TicketIncidentPayload(OrmModel):
    incident_id: str = Field(min_length=1, max_length=36)
    provider: TicketProvider
    target: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1)
    service_name: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    severity: str = Field(min_length=1, max_length=50)
    confidence: float = Field(ge=0.0, le=1.0)
    labels: list[str] = Field(default_factory=list)
    dashboard_url: str | None = Field(default=None, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DeliveryRecordResponse(OrmModel):
    id: str
    incident_id: str
    delivery_type: DeliveryType
    provider: str | None = None
    target: str
    status: DeliveryStatus
    idempotency_key: str | None = None
    analysis_output_hash: str | None = None
    attempt_count: int = Field(ge=0)
    last_attempt_at: datetime | None = None
    external_id: str | None = None
    external_url: str | None = None
    payload_json: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class DeliveryStateResponse(OrmModel):
    delivery_type: DeliveryType
    status: DeliveryStatus | None = None
    target: str | None = None
    external_url: str | None = None
    error_message: str | None = None


class IncidentDeliveryStateResponse(OrmModel):
    incident_id: str
    overall_status: DeliveryStatus | None = None
    slack: DeliveryStateResponse | None = None
    ticket: DeliveryStateResponse | None = None


class IncidentDeliveryRequest(OrmModel):
    deliver_slack: bool = True
    deliver_ticket: bool = True
    force_retry: bool = False


class IncidentDeliveryResponse(OrmModel):
    incident_id: str
    status: str
    deliveries: list[DeliveryRecordResponse]
    delivery_state: IncidentDeliveryStateResponse
