import pytest
from fastapi import HTTPException

from app.api.routes.incidents import (
    get_incident_endpoint,
    list_incidents_endpoint,
    manual_trigger_incident,
    resolve_incident_endpoint,
)
from app.api.routes.jobs import get_job_endpoint
from app.schemas.connections import GitHubConnectionCreate, LokiConnectionCreate
from app.schemas.incidents import ManualIncidentTriggerRequest
from app.services.connection_service import create_github_connection, create_loki_connection
from app.services.job_service import JOB_TYPE_INCIDENT_ANALYSIS


def test_manual_incident_trigger_creates_incident_and_analysis_job(
    db_session,
    fake_queue,
):
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )
    log_source = create_loki_connection(
        db_session,
        LokiConnectionCreate(
            name="Local Loki",
            base_url="http://localhost:3100",
            default_query="demo-order-service",
        ),
    )

    response = manual_trigger_incident(
        ManualIncidentTriggerRequest(
            title="Manual demo incident",
            service_name="demo-order-service",
            repository_connection_id=repository.id,
            log_connection_id=log_source.id,
            summary="Placeholder incident created from manual trigger.",
        ),
        db=db_session,
        queue_service=fake_queue,
    )
    incident = get_incident_endpoint(response.incident_id, db=db_session)
    job = get_job_endpoint(response.analysis_job_id, db=db_session)

    assert response.status == "queued"
    assert incident.title == "Manual demo incident"
    assert incident.repository_connection_id == repository.id
    assert incident.source_log_connection_id == log_source.id
    assert job.job_type == JOB_TYPE_INCIDENT_ANALYSIS
    assert job.status == "queued"
    assert job.sqs_message_id == fake_queue.message_id
    assert fake_queue.messages[0]["event_type"] == "incident.analysis.requested"
    assert fake_queue.messages[0]["incident_id"] == incident.id


def test_incident_list_and_missing_detail(db_session, fake_queue):
    response = manual_trigger_incident(
        ManualIncidentTriggerRequest(
            title="Manual demo incident",
            service_name="demo-order-service",
        ),
        db=db_session,
        queue_service=fake_queue,
    )

    listed = list_incidents_endpoint(db=db_session)

    assert [incident.id for incident in listed] == [response.incident_id]

    with pytest.raises(HTTPException) as missing_incident:
        get_incident_endpoint("missing-incident", db=db_session)

    assert missing_incident.value.status_code == 404
    assert missing_incident.value.detail["code"] == "resource_not_found"


def test_resolve_incident_endpoint_marks_incident_resolved(db_session, fake_queue):
    response = manual_trigger_incident(
        ManualIncidentTriggerRequest(
            title="Manual demo incident",
            service_name="demo-order-service",
        ),
        db=db_session,
        queue_service=fake_queue,
    )

    resolved = resolve_incident_endpoint(response.incident_id, db=db_session)

    assert resolved.id == response.incident_id
    assert resolved.resolved_at is not None


def test_missing_job_returns_404(db_session):
    with pytest.raises(HTTPException) as missing_job:
        get_job_endpoint("missing-job", db=db_session)

    assert missing_job.value.status_code == 404
    assert missing_job.value.detail["code"] == "resource_not_found"
