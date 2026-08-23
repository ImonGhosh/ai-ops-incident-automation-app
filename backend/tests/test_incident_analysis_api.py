import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.routes.incidents import (
    analyze_incident_endpoint,
    get_incident_analysis_endpoint,
)
from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.agents.runtime import StaticAgentRuntime
from app.core.runtime_paths import RuntimePaths
from app.db.models import AgentRun, Job
from app.schemas.connections import GitHubConnectionCreate
from app.schemas.incidents import ManualIncidentTriggerRequest
from app.services.connection_service import create_github_connection
from app.services.incident_service import create_manual_incident
from app.services.job_service import (
    INCIDENT_STATUS_ANALYSIS_COMPLETED,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_QUEUED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    JOB_TYPE_INCIDENT_DELIVERY,
    RESOURCE_TYPE_INCIDENT,
    create_queued_job,
)
from app.services.repository_snapshot_service import (
    create_repository_snapshot,
    mark_repository_snapshot_completed,
)


def runtime_paths_for(tmp_path: Path) -> RuntimePaths:
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    return runtime_paths


def create_repository_with_snapshot(db_session, runtime_paths: RuntimePaths):
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )
    snapshot_path = runtime_paths.repos / repository.id / "snapshots" / ("a" * 40)
    snapshot_path.mkdir(parents=True)
    (snapshot_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
    )
    mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha="a" * 40,
        local_path=str(snapshot_path),
    )
    return repository


def create_incident(db_session, repository_id: str | None):
    return create_manual_incident(
        db_session,
        ManualIncidentTriggerRequest(
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            severity="high",
            repository_connection_id=repository_id,
            summary="Runtime error detected.",
        ),
    )


def write_logs(runtime_paths: RuntimePaths, incident_id: str):
    incident_dir = runtime_paths.incidents / incident_id
    incident_dir.mkdir(parents=True, exist_ok=True)
    (incident_dir / "logs.json").write_text(
        json.dumps(
            {
                "incident_id": incident_id,
                "records": [
                    {
                        "timestamp": "2026-08-13T10:00:00Z",
                        "severity_text": "ERROR",
                        "service": "demo-order-service",
                        "environment": "local",
                        "message": "RuntimeError raised",
                        "body": "RuntimeError raised",
                        "error_type": "RuntimeError",
                        "labels": {"service": "demo-order-service"},
                        "attributes": {},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def build_output(incident_id: str) -> IncidentAnalysisOutput:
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


def test_analyze_incident_endpoint_processes_existing_queued_job(db_session, tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident = create_incident(db_session, repository.id)
    write_logs(runtime_paths, incident.id)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
        payload={"incident_id": incident.id},
    )

    response = analyze_incident_endpoint(
        incident.id,
        db=db_session,
        runtime_paths=runtime_paths,
        agent_runtime=StaticAgentRuntime(
            build_output(incident.id),
            tool_calls=["search_repository_text", "read_repository_file"],
        ),
    )

    db_session.refresh(job)
    db_session.refresh(incident)
    assert response.incident_id == incident.id
    assert response.job_id == job.id
    assert response.status == INCIDENT_STATUS_ANALYSIS_COMPLETED
    assert response.delivery_job_id is not None
    assert response.analysis.incident_id == incident.id
    assert response.tool_calls == ["search_repository_text", "read_repository_file"]
    assert job.status == JOB_STATUS_COMPLETED
    assert incident.status == INCIDENT_STATUS_ANALYSIS_COMPLETED
    assert db_session.query(AgentRun).filter_by(job_id=job.id).count() == 1

    delivery_job = db_session.get(Job, response.delivery_job_id)
    assert delivery_job.job_type == JOB_TYPE_INCIDENT_DELIVERY
    assert delivery_job.status == JOB_STATUS_QUEUED
    assert delivery_job.resource_type == RESOURCE_TYPE_INCIDENT
    assert delivery_job.resource_id == incident.id


def test_analyze_incident_endpoint_creates_job_when_none_is_queued(db_session, tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident = create_incident(db_session, repository.id)
    write_logs(runtime_paths, incident.id)

    response = analyze_incident_endpoint(
        incident.id,
        db=db_session,
        runtime_paths=runtime_paths,
        agent_runtime=StaticAgentRuntime(build_output(incident.id)),
    )

    assert response.incident_id == incident.id
    assert db_session.query(AgentRun).filter_by(job_id=response.job_id).count() == 1


def test_get_incident_analysis_endpoint_reads_analysis_json(db_session, tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident = create_incident(db_session, repository.id)
    write_logs(runtime_paths, incident.id)
    analyze_incident_endpoint(
        incident.id,
        db=db_session,
        runtime_paths=runtime_paths,
        agent_runtime=StaticAgentRuntime(build_output(incident.id)),
    )

    analysis = get_incident_analysis_endpoint(
        incident.id,
        db=db_session,
        runtime_paths=runtime_paths,
    )

    assert analysis.incident_id == incident.id
    assert analysis.severity == "high"


def test_get_incident_analysis_endpoint_returns_404_for_missing_analysis(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_incident(db_session, repository_id=None)

    with pytest.raises(HTTPException) as exc_info:
        get_incident_analysis_endpoint(
            incident.id,
            db=db_session,
            runtime_paths=runtime_paths,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail["code"] == "resource_not_found"


def test_analyze_incident_endpoint_returns_400_for_service_failure(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_incident(db_session, repository_id=None)

    with pytest.raises(HTTPException) as exc_info:
        analyze_incident_endpoint(
            incident.id,
            db=db_session,
            runtime_paths=runtime_paths,
            agent_runtime=StaticAgentRuntime(build_output(incident.id)),
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail["code"] == "invalid_incident_analysis_request"
