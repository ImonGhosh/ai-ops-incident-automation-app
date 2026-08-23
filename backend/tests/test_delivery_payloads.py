from datetime import datetime, timezone

import pytest

from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.core.config import Settings
from app.db.models import Incident
from app.services.delivery_payloads import (
    build_delivery_metadata,
    build_slack_incident_payload,
    build_ticket_incident_payload,
    build_ticket_labels,
    resolve_ticket_target,
    slug_label,
)
from app.services.delivery_service import DeliveryConfigurationError


def build_incident() -> Incident:
    return Incident(
        id="incident-123",
        title="demo-order-service: RuntimeError",
        service_name="demo-order-service",
        environment="local",
        severity="medium",
        status="analysis_completed",
        fingerprint="fingerprint-123",
        first_seen_at=datetime(2026, 8, 21, 10, 0, tzinfo=timezone.utc),
        last_seen_at=datetime(2026, 8, 21, 10, 5, tzinfo=timezone.utc),
        occurrence_count=3,
        summary="Detection summary.",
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
            ),
            AnalysisEvidenceItem(
                type="code",
                source="app/routes.py",
                detail="The route intentionally raises RuntimeError.",
            ),
        ],
        recommended_actions=[
            "Inspect the controlled error route.",
            "Confirm this is not enabled in production.",
        ],
        slack_message="demo-order-service raised a high-severity RuntimeError.",
        ticket_title="demo-order-service RuntimeError",
        ticket_body="Investigate the controlled runtime exception route.",
    )


def test_build_slack_incident_payload_maps_analysis_and_incident_fields():
    payload = build_slack_incident_payload(
        incident=build_incident(),
        analysis=build_analysis(),
        settings=Settings(
            env_values={
                "SLACK_CHANNEL_ID": "C123456",
            }
        ),
        dashboard_url="http://127.0.0.1:3000/incidents/incident-123",
    )

    assert payload.incident_id == "incident-123"
    assert payload.channel_id == "C123456"
    assert payload.text == "demo-order-service raised a high-severity RuntimeError."
    assert payload.title == "demo-order-service: RuntimeError"
    assert payload.service_name == "demo-order-service"
    assert payload.environment == "local"
    assert payload.severity == "high"
    assert payload.confidence == 0.82
    assert payload.summary == "The demo service raised a runtime exception."
    assert payload.dashboard_url == "http://127.0.0.1:3000/incidents/incident-123"
    assert payload.metadata["fingerprint"] == "fingerprint-123"
    assert payload.metadata["evidence_count"] == 2


def test_build_slack_incident_payload_allows_channel_override():
    payload = build_slack_incident_payload(
        incident=build_incident(),
        analysis=build_analysis(),
        settings=Settings(env_values={"SLACK_CHANNEL_ID": "C123456"}),
        channel_id="COVERRIDE",
    )

    assert payload.channel_id == "COVERRIDE"


def test_build_slack_incident_payload_requires_channel_id():
    with pytest.raises(DeliveryConfigurationError, match="SLACK_CHANNEL_ID"):
        build_slack_incident_payload(
            incident=build_incident(),
            analysis=build_analysis(),
            settings=Settings(env_values={}),
        )


def test_build_ticket_incident_payload_maps_github_ticket_fields():
    payload = build_ticket_incident_payload(
        incident=build_incident(),
        analysis=build_analysis(),
        settings=Settings(
            env_values={
                "TICKET_PROVIDER": "github",
                "TICKET_REPOSITORY": "owner/repo",
            }
        ),
        dashboard_url="http://127.0.0.1:3000/incidents/incident-123",
    )

    assert payload.incident_id == "incident-123"
    assert payload.provider == "github"
    assert payload.target == "owner/repo"
    assert payload.title == "demo-order-service RuntimeError"
    assert payload.body == "Investigate the controlled runtime exception route."
    assert payload.service_name == "demo-order-service"
    assert payload.environment == "local"
    assert payload.severity == "high"
    assert payload.confidence == 0.82
    assert payload.labels == [
        "incident",
        "ai-ops",
        "severity-high",
        "service-demo-order-service",
        "env-local",
    ]
    assert payload.dashboard_url == "http://127.0.0.1:3000/incidents/incident-123"
    assert payload.metadata["recommended_actions"] == [
        "Inspect the controlled error route.",
        "Confirm this is not enabled in production.",
    ]


def test_build_ticket_incident_payload_allows_target_override():
    payload = build_ticket_incident_payload(
        incident=build_incident(),
        analysis=build_analysis(),
        settings=Settings(
            env_values={
                "TICKET_PROVIDER": "github",
                "TICKET_REPOSITORY": "owner/repo",
            }
        ),
        target="override/repo",
    )

    assert payload.target == "override/repo"


def test_build_ticket_incident_payload_uses_project_key_for_non_github_provider():
    payload = build_ticket_incident_payload(
        incident=build_incident(),
        analysis=build_analysis(),
        settings=Settings(
            env_values={
                "TICKET_PROVIDER": "jira",
                "TICKET_PROJECT_KEY": "OPS",
            }
        ),
    )

    assert payload.provider == "jira"
    assert payload.target == "OPS"


def test_resolve_ticket_target_requires_provider_specific_setting():
    with pytest.raises(DeliveryConfigurationError, match="TICKET_REPOSITORY"):
        resolve_ticket_target(
            Settings(
                env_values={
                    "TICKET_PROVIDER": "github",
                }
            )
        )

    with pytest.raises(DeliveryConfigurationError, match="TICKET_PROJECT_KEY"):
        resolve_ticket_target(
            Settings(
                env_values={
                    "TICKET_PROVIDER": "linear",
                }
            )
        )


def test_payload_builders_validate_incident_analysis_match():
    incident = build_incident()
    analysis = build_analysis("other-incident")

    with pytest.raises(ValueError, match="does not match"):
        build_slack_incident_payload(
            incident=incident,
            analysis=analysis,
            settings=Settings(env_values={"SLACK_CHANNEL_ID": "C123456"}),
        )

    with pytest.raises(ValueError, match="does not match"):
        build_ticket_incident_payload(
            incident=incident,
            analysis=analysis,
            settings=Settings(
                env_values={
                    "TICKET_PROVIDER": "github",
                    "TICKET_REPOSITORY": "owner/repo",
                }
            ),
        )


def test_build_ticket_labels_are_slugged_unique_and_bounded():
    incident = build_incident()
    incident.service_name = "Demo Order Service!!!"
    incident.environment = "Local/Dev"

    labels = build_ticket_labels(incident, build_analysis())

    assert labels == [
        "incident",
        "ai-ops",
        "severity-high",
        "service-demo-order-service",
        "env-local-dev",
    ]
    assert slug_label("  A Very Long Label " + ("x" * 100)) == (
        "a-very-long-label-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
    )


def test_build_delivery_metadata_serializes_optional_dates():
    metadata = build_delivery_metadata(build_incident(), build_analysis())

    assert metadata["incident_id"] == "incident-123"
    assert metadata["fingerprint"] == "fingerprint-123"
    assert metadata["occurrence_count"] == 3
    assert metadata["first_seen_at"] == "2026-08-21T10:00:00+00:00"
    assert metadata["last_seen_at"] == "2026-08-21T10:05:00+00:00"
    assert metadata["suspected_root_cause"] == (
        "A controlled runtime exception was triggered."
    )
    assert metadata["evidence_count"] == 2
