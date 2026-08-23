import json
from pathlib import Path

import pytest

from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.agents.runtime import StaticAgentRuntime
from app.core.config import Settings
from app.core.runtime_paths import RuntimePaths
from app.db.models import AgentRun, Job
from app.schemas.connections import GitHubConnectionCreate
from app.schemas.incidents import ManualIncidentTriggerRequest
from app.services.connection_service import create_github_connection
from app.services.incident_analysis_service import (
    AGENT_RUN_STATUS_COMPLETED,
    AGENT_RUN_STATUS_FAILED,
    IncidentAnalysisServiceError,
    build_incident_analysis_input,
    ensure_incident_delivery_job,
    process_incident_analysis_job,
)
from app.services.incident_service import create_manual_incident
from app.services.job_service import (
    INCIDENT_STATUS_ANALYSIS_COMPLETED,
    INCIDENT_STATUS_FAILED,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_STATUS_QUEUED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    JOB_TYPE_INCIDENT_DELIVERY,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_INCIDENT,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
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


def settings_for_tests() -> Settings:
    return Settings(
        env_values={
            "AGENT_MODEL_PROVIDER": "test",
            "AGENT_MODEL_NAME": "unit-test-model",
            "AGENT_MAX_LOG_RECORDS": "2",
            "AGENT_MAX_TOOL_CALLS": "4",
            "AGENT_MAX_SEARCH_RESULTS": "3",
            "AGENT_MAX_FILE_READ_BYTES": "128",
        }
    )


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
    (snapshot_path / "app.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")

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


def create_incident_and_job(db_session, repository_id: str | None):
    incident = create_manual_incident(
        db_session,
        ManualIncidentTriggerRequest(
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            severity="high",
            repository_connection_id=repository_id,
            summary="Runtime error detected.",
        ),
    )
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
        payload={
            "incident_id": incident.id,
            "repository_connection_id": repository_id,
        },
    )
    return incident, job


def write_logs(runtime_paths: RuntimePaths, incident_id: str, count: int = 1):
    incident_dir = runtime_paths.incidents / incident_id
    incident_dir.mkdir(parents=True, exist_ok=True)
    records = [
        {
            "timestamp": "2026-08-13T10:00:00Z",
            "severity_text": "ERROR",
            "service": "demo-order-service",
            "environment": "local",
            "message": f"RuntimeError raised {index}",
            "body": f"RuntimeError raised {index}",
            "error_type": "RuntimeError",
            "labels": {"service": "demo-order-service"},
            "attributes": {},
        }
        for index in range(count)
    ]
    (incident_dir / "logs.json").write_text(
        json.dumps(
            {
                "incident_id": incident_id,
                "records": records,
            }
        ),
        encoding="utf-8",
    )


def build_output(incident_id: str, confidence: float = 0.8) -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id=incident_id,
        summary="The demo service raised a runtime exception.",
        severity="high",
        confidence=confidence,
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


def test_process_incident_analysis_job_persists_output_and_statuses(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, job = create_incident_and_job(db_session, repository.id)
    write_logs(runtime_paths, incident.id, count=2)
    runtime = StaticAgentRuntime(
        build_output(incident.id),
        tool_calls=[
            "inspect_repository_metadata",
            "search_repository_text",
            "search_repository_text",
            "read_repository_file",
        ],
    )

    result = process_incident_analysis_job(
        db=db_session,
        runtime_paths=runtime_paths,
        job_id=job.id,
        agent_runtime=runtime,
        app_settings=settings_for_tests(),
    )

    db_session.refresh(job)
    db_session.refresh(incident)
    agent_run = db_session.get(AgentRun, result.agent_run_id)
    analysis_payload = json.loads(result.analysis_path.read_text(encoding="utf-8"))
    agent_output = json.loads(agent_run.output_json)
    agent_input = json.loads(agent_run.input_json)
    tool_calls = json.loads(agent_run.tool_calls_json)

    assert result.incident_id == incident.id
    assert result.job_id == job.id
    assert result.delivery_job_id is not None
    assert result.analysis_path == runtime_paths.incidents / incident.id / "analysis.json"
    assert analysis_payload["incident_id"] == incident.id
    assert agent_output == analysis_payload
    assert tool_calls == [
        "inspect_repository_metadata",
        "search_repository_text",
        "read_repository_file",
    ]
    assert agent_input["limits"]["max_log_records"] == 2
    assert len(agent_input["logs"]) == 2
    assert agent_input["repository"]["repository_connection_id"] == repository.id
    assert job.status == JOB_STATUS_COMPLETED
    assert incident.status == INCIDENT_STATUS_ANALYSIS_COMPLETED
    assert incident.summary == result.output.summary
    assert incident.severity == result.output.severity
    assert agent_run.status == AGENT_RUN_STATUS_COMPLETED
    assert agent_run.runtime == "static"
    assert agent_run.error_message is None

    delivery_job = db_session.get(Job, result.delivery_job_id)
    delivery_payload = json.loads(delivery_job.payload_json)
    assert delivery_job.job_type == JOB_TYPE_INCIDENT_DELIVERY
    assert delivery_job.status == JOB_STATUS_QUEUED
    assert delivery_job.resource_type == RESOURCE_TYPE_INCIDENT
    assert delivery_job.resource_id == incident.id
    assert delivery_payload["event_type"] == "incident.delivery.requested"
    assert delivery_payload["job_id"] == delivery_job.id
    assert delivery_payload["incident_id"] == incident.id
    assert delivery_payload["deliver_slack"] is True
    assert delivery_payload["deliver_ticket"] is True
    assert delivery_payload["force_retry"] is False


def test_build_incident_analysis_input_uses_latest_snapshot_and_limits(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, _ = create_incident_and_job(db_session, repository.id)
    write_logs(runtime_paths, incident.id, count=3)

    analysis_input = build_incident_analysis_input(
        db=db_session,
        runtime_paths=runtime_paths,
        incident=incident,
        app_settings=settings_for_tests(),
    )

    assert analysis_input.incident.id == incident.id
    assert len(analysis_input.logs) == 2
    assert analysis_input.repository is not None
    assert analysis_input.repository.config_files == ["pyproject.toml"]
    assert analysis_input.repository.snapshot.commit_sha == "a" * 40
    assert analysis_input.limits.max_file_read_bytes == 128


def test_process_incident_analysis_job_fails_for_missing_logs(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, job = create_incident_and_job(db_session, repository.id)

    with pytest.raises(IncidentAnalysisServiceError, match="Missing incident log evidence"):
        process_incident_analysis_job(
            db=db_session,
            runtime_paths=runtime_paths,
            job_id=job.id,
            agent_runtime=StaticAgentRuntime(build_output(incident.id)),
            app_settings=settings_for_tests(),
        )

    db_session.refresh(job)
    db_session.refresh(incident)
    agent_run = db_session.query(AgentRun).filter_by(job_id=job.id).one()
    assert job.status == JOB_STATUS_FAILED
    assert incident.status == INCIDENT_STATUS_FAILED
    assert agent_run.status == AGENT_RUN_STATUS_FAILED
    assert "Missing incident log evidence" in agent_run.error_message
    assert db_session.query(Job).filter_by(job_type=JOB_TYPE_INCIDENT_DELIVERY).count() == 0


def test_process_incident_analysis_job_fails_for_missing_incident(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="missing-incident",
        payload={"incident_id": "missing-incident"},
    )

    with pytest.raises(IncidentAnalysisServiceError, match="Incident was not found"):
        process_incident_analysis_job(
            db=db_session,
            runtime_paths=runtime_paths,
            job_id=job.id,
            agent_runtime=StaticAgentRuntime(build_output("missing-incident")),
            app_settings=settings_for_tests(),
        )

    assert db_session.query(AgentRun).filter_by(job_id=job.id).count() == 0


def test_process_incident_analysis_job_fails_for_missing_snapshot(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )
    incident, job = create_incident_and_job(db_session, repository.id)
    write_logs(runtime_paths, incident.id)

    with pytest.raises(IncidentAnalysisServiceError, match="no successful snapshot"):
        process_incident_analysis_job(
            db=db_session,
            runtime_paths=runtime_paths,
            job_id=job.id,
            agent_runtime=StaticAgentRuntime(build_output(incident.id)),
            app_settings=settings_for_tests(),
        )

    db_session.refresh(job)
    db_session.refresh(incident)
    agent_run = db_session.query(AgentRun).filter_by(job_id=job.id).one()
    assert job.status == JOB_STATUS_FAILED
    assert incident.status == INCIDENT_STATUS_FAILED
    assert agent_run.status == AGENT_RUN_STATUS_FAILED


def test_process_incident_analysis_job_fails_for_runtime_validation_error(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, job = create_incident_and_job(db_session, repository.id)
    write_logs(runtime_paths, incident.id)

    with pytest.raises(IncidentAnalysisServiceError, match="does not match"):
        process_incident_analysis_job(
            db=db_session,
            runtime_paths=runtime_paths,
            job_id=job.id,
            agent_runtime=StaticAgentRuntime(build_output("other-incident")),
            app_settings=settings_for_tests(),
        )

    db_session.refresh(job)
    db_session.refresh(incident)
    agent_run = db_session.query(AgentRun).filter_by(job_id=job.id).one()
    assert job.status == JOB_STATUS_FAILED
    assert incident.status == INCIDENT_STATUS_FAILED
    assert agent_run.status == AGENT_RUN_STATUS_FAILED
    assert "does not match" in agent_run.error_message


def test_process_incident_analysis_job_rejects_wrong_job_type_before_agent_run(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, _ = create_incident_and_job(db_session, repository.id)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository.id,
    )

    with pytest.raises(IncidentAnalysisServiceError, match="not an incident analysis"):
        process_incident_analysis_job(
            db=db_session,
            runtime_paths=runtime_paths,
            job_id=job.id,
            agent_runtime=StaticAgentRuntime(build_output(incident.id)),
            app_settings=settings_for_tests(),
        )

    assert db_session.query(AgentRun).filter_by(job_id=job.id).count() == 0


def test_process_incident_analysis_job_persists_low_confidence_output_as_completed(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, job = create_incident_and_job(db_session, repository.id)
    write_logs(runtime_paths, incident.id)

    result = process_incident_analysis_job(
        db=db_session,
        runtime_paths=runtime_paths,
        job_id=job.id,
        agent_runtime=StaticAgentRuntime(build_output(incident.id, confidence=0.2)),
        app_settings=settings_for_tests(),
    )

    db_session.refresh(job)
    db_session.refresh(incident)
    agent_run = db_session.query(AgentRun).filter_by(job_id=job.id).one()
    assert result.output.confidence == 0.2
    assert job.status == JOB_STATUS_COMPLETED
    assert incident.status == INCIDENT_STATUS_ANALYSIS_COMPLETED
    assert agent_run.status == AGENT_RUN_STATUS_COMPLETED


def test_process_incident_analysis_job_reuses_active_delivery_job(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    repository = create_repository_with_snapshot(db_session, runtime_paths)
    incident, job = create_incident_and_job(db_session, repository.id)
    write_logs(runtime_paths, incident.id)
    existing_delivery_job = ensure_incident_delivery_job(db_session, incident.id)

    result = process_incident_analysis_job(
        db=db_session,
        runtime_paths=runtime_paths,
        job_id=job.id,
        agent_runtime=StaticAgentRuntime(build_output(incident.id)),
        app_settings=settings_for_tests(),
    )

    delivery_jobs = (
        db_session.query(Job)
        .filter_by(job_type=JOB_TYPE_INCIDENT_DELIVERY, resource_id=incident.id)
        .all()
    )
    assert result.delivery_job_id == existing_delivery_job.id
    assert len(delivery_jobs) == 1
