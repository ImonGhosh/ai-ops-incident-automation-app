import pytest
from fastapi import HTTPException

from app.agents.artifacts import write_incident_analysis_output
from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.api.routes.deliveries import get_delivery_endpoint
from app.api.routes.incidents import deliver_incident_endpoint
from app.core.config import Settings
from app.core.runtime_paths import RuntimePaths
from app.schemas.deliveries import IncidentDeliveryRequest
from app.schemas.incidents import ManualIncidentTriggerRequest
from app.services.incident_service import create_manual_incident
from app.services.job_service import INCIDENT_STATUS_ANALYSIS_COMPLETED


def runtime_paths_for(tmp_path) -> RuntimePaths:
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    return runtime_paths


def settings_for_delivery() -> Settings:
    return Settings(
        env_values={
            "DELIVERY_MODE": "fake",
            "SLACK_CHANNEL_ID": "C123456",
            "TICKET_PROVIDER": "github",
            "TICKET_REPOSITORY": "owner/repo",
        }
    )


def create_analyzed_incident(db_session, runtime_paths: RuntimePaths):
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
    write_incident_analysis_output(runtime_paths, build_analysis(incident.id))
    return incident


def build_analysis(incident_id: str) -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id=incident_id,
        summary="The demo service raised a runtime exception.",
        severity="high",
        confidence=0.8,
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


def test_deliver_incident_endpoint_sends_fake_delivery_and_returns_state(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_analyzed_incident(db_session, runtime_paths)

    response = deliver_incident_endpoint(
        incident.id,
        IncidentDeliveryRequest(),
        db=db_session,
        runtime_paths=runtime_paths,
        app_settings=settings_for_delivery(),
    )

    assert response.incident_id == incident.id
    assert response.status == "sent"
    assert len(response.deliveries) == 2
    assert {delivery.delivery_type for delivery in response.deliveries} == {
        "slack",
        "ticket",
    }
    assert response.delivery_state.overall_status == "sent"
    assert response.delivery_state.slack.status == "sent"
    assert response.delivery_state.ticket.status == "sent"


def test_get_delivery_endpoint_returns_persisted_delivery_record(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_analyzed_incident(db_session, runtime_paths)
    response = deliver_incident_endpoint(
        incident.id,
        IncidentDeliveryRequest(deliver_slack=True, deliver_ticket=False),
        db=db_session,
        runtime_paths=runtime_paths,
        app_settings=settings_for_delivery(),
    )

    delivery = get_delivery_endpoint(response.deliveries[0].id, db=db_session)

    assert delivery.id == response.deliveries[0].id
    assert delivery.incident_id == incident.id
    assert delivery.delivery_type == "slack"
    assert delivery.status == "sent"


def test_deliver_incident_endpoint_rejects_incident_without_completed_analysis(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_manual_incident(
        db_session,
        ManualIncidentTriggerRequest(
            title="Manual demo incident",
            service_name="demo-order-service",
        ),
    )

    with pytest.raises(HTTPException) as exc_info:
        deliver_incident_endpoint(
            incident.id,
            IncidentDeliveryRequest(),
            db=db_session,
            runtime_paths=runtime_paths,
            app_settings=settings_for_delivery(),
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail["code"] == "invalid_incident_delivery_request"


def test_deliver_incident_endpoint_returns_404_for_missing_analysis_artifact(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_manual_incident(
        db_session,
        ManualIncidentTriggerRequest(
            title="Manual demo incident",
            service_name="demo-order-service",
        ),
    )
    incident.status = INCIDENT_STATUS_ANALYSIS_COMPLETED
    db_session.add(incident)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        deliver_incident_endpoint(
            incident.id,
            IncidentDeliveryRequest(),
            db=db_session,
            runtime_paths=runtime_paths,
            app_settings=settings_for_delivery(),
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail["code"] == "resource_not_found"


def test_get_delivery_endpoint_returns_404_for_missing_record(db_session):
    with pytest.raises(HTTPException) as exc_info:
        get_delivery_endpoint("missing-delivery", db=db_session)

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail["code"] == "resource_not_found"
