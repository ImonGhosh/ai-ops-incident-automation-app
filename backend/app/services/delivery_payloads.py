from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.agents.models import IncidentAnalysisOutput
from app.core.config import Settings
from app.db.models import Incident
from app.schemas.deliveries import SlackIncidentPayload, TicketIncidentPayload
from app.services.delivery_service import DeliveryConfigurationError


DEFAULT_TICKET_LABELS = ("incident", "ai-ops")
MAX_GITHUB_LABEL_LENGTH = 50


def build_slack_incident_payload(
    *,
    incident: Incident,
    analysis: IncidentAnalysisOutput,
    settings: Settings,
    dashboard_url: str | None = None,
    channel_id: str | None = None,
) -> SlackIncidentPayload:
    analysis.validate_incident_id(incident.id)
    resolved_channel_id = channel_id or settings.slack_channel_id
    if resolved_channel_id is None or not resolved_channel_id.strip():
        raise DeliveryConfigurationError(
            "SLACK_CHANNEL_ID is required to build Slack delivery payload."
        )

    return SlackIncidentPayload(
        incident_id=incident.id,
        channel_id=resolved_channel_id.strip(),
        text=analysis.slack_message,
        title=incident.title,
        service_name=incident.service_name,
        environment=incident.environment,
        severity=analysis.severity,
        confidence=analysis.confidence,
        summary=analysis.summary,
        dashboard_url=dashboard_url,
        metadata=build_delivery_metadata(incident, analysis),
    )


def build_ticket_incident_payload(
    *,
    incident: Incident,
    analysis: IncidentAnalysisOutput,
    settings: Settings,
    dashboard_url: str | None = None,
    target: str | None = None,
) -> TicketIncidentPayload:
    analysis.validate_incident_id(incident.id)
    resolved_target = target or resolve_ticket_target(settings)

    return TicketIncidentPayload(
        incident_id=incident.id,
        provider=settings.ticket_provider,
        target=resolved_target,
        title=analysis.ticket_title,
        body=analysis.ticket_body,
        service_name=incident.service_name,
        environment=incident.environment,
        severity=analysis.severity,
        confidence=analysis.confidence,
        labels=build_ticket_labels(incident, analysis),
        dashboard_url=dashboard_url,
        metadata=build_delivery_metadata(incident, analysis),
    )


def resolve_ticket_target(settings: Settings) -> str:
    if settings.ticket_provider == "github":
        target = settings.ticket_repository
        setting_name = "TICKET_REPOSITORY"
    else:
        target = settings.ticket_project_key
        setting_name = "TICKET_PROJECT_KEY"

    if target is None or not target.strip():
        raise DeliveryConfigurationError(
            f"{setting_name} is required to build {settings.ticket_provider} "
            "ticket payload."
        )
    return target.strip()


def build_ticket_labels(
    incident: Incident,
    analysis: IncidentAnalysisOutput,
) -> list[str]:
    labels = [
        *DEFAULT_TICKET_LABELS,
        f"severity-{analysis.severity}",
        f"service-{slug_label(incident.service_name)}",
        f"env-{slug_label(incident.environment)}",
    ]
    return unique_non_empty_labels(labels)


def unique_non_empty_labels(labels: list[str]) -> list[str]:
    unique_labels: list[str] = []
    for label in labels:
        normalized = slug_label(label)
        if normalized and normalized not in unique_labels:
            unique_labels.append(normalized)
    return unique_labels


def slug_label(value: str) -> str:
    label = re.sub(r"[^a-z0-9._-]+", "-", value.strip().lower())
    label = label.strip("-._")
    return label[:MAX_GITHUB_LABEL_LENGTH]


def build_delivery_metadata(
    incident: Incident,
    analysis: IncidentAnalysisOutput,
) -> dict[str, Any]:
    return {
        "incident_id": incident.id,
        "fingerprint": incident.fingerprint,
        "occurrence_count": incident.occurrence_count,
        "first_seen_at": isoformat_or_none(incident.first_seen_at),
        "last_seen_at": isoformat_or_none(incident.last_seen_at),
        "suspected_root_cause": analysis.suspected_root_cause,
        "recommended_actions": analysis.recommended_actions,
        "evidence_count": len(analysis.evidence),
    }


def isoformat_or_none(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()
