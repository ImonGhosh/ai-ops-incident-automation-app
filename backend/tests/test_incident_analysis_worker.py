from pathlib import Path

import pytest

from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.core.runtime_paths import RuntimePaths
from app.services.incident_analysis_service import IncidentAnalysisServiceResult
from app.services.job_service import (
    JOB_STATUS_COMPLETED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_INCIDENT,
    create_queued_job,
    mark_job_completed,
)
from app.workers import incident_analysis_worker
from app.workers.incident_analysis_worker import (
    IncidentAnalysisWorkerError,
    get_next_queued_incident_analysis_job,
    main,
    process_incident_analysis_job_by_id,
    run_incident_analysis_once,
)


def runtime_paths_for(tmp_path: Path) -> RuntimePaths:
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    return runtime_paths


def build_output() -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id="incident-123",
        summary="Analysis complete.",
        severity="high",
        confidence=0.8,
        suspected_root_cause="A controlled exception was triggered.",
        evidence=[
            AnalysisEvidenceItem(
                type="log",
                source="logs.json#records[0]",
                detail="The log records the error.",
            )
        ],
        recommended_actions=["Inspect the controlled error route."],
        slack_message="Incident analyzed.",
        ticket_title="Incident analysis",
        ticket_body="Detailed analysis.",
    )


def build_result(job_id: str) -> IncidentAnalysisServiceResult:
    return IncidentAnalysisServiceResult(
        incident_id="incident-123",
        job_id=job_id,
        agent_run_id="agent-run-123",
        analysis_path=Path("runtime/incidents/incident-123/analysis.json"),
        output=build_output(),
    )


def test_get_next_queued_incident_analysis_job_returns_oldest_queued_job(db_session):
    completed_job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-completed",
    )
    mark_job_completed(db_session, completed_job)
    first_job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-1",
    )
    create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-2",
    )

    assert get_next_queued_incident_analysis_job(db_session).id == first_job.id


def test_run_incident_analysis_once_returns_noop_when_no_queued_jobs(db_session, tmp_path):
    result = run_incident_analysis_once(
        db=db_session,
        runtime_paths=runtime_paths_for(tmp_path),
    )

    assert result.processed is False
    assert "No queued" in result.message


def test_run_incident_analysis_once_ignores_non_analysis_jobs(db_session, tmp_path):
    create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type="repository_connection",
        resource_id="repo-123",
    )

    result = run_incident_analysis_once(
        db=db_session,
        runtime_paths=runtime_paths_for(tmp_path),
    )

    assert result.processed is False
    assert "No queued" in result.message


def test_run_incident_analysis_once_processes_selected_job(
    db_session,
    tmp_path,
    monkeypatch,
):
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-123",
    )
    calls = {}

    def fake_process(*, db, runtime_paths, job_id, app_settings=None):
        calls["job_id"] = job_id
        return build_result(job_id)

    monkeypatch.setattr(
        incident_analysis_worker,
        "process_incident_analysis_job_by_id",
        fake_process,
    )

    result = run_incident_analysis_once(
        db=db_session,
        runtime_paths=runtime_paths_for(tmp_path),
        job_id=job.id,
    )

    assert result.processed is True
    assert result.result.job_id == job.id
    assert calls["job_id"] == job.id
    assert result.to_dict()["agent_run_id"] == "agent-run-123"


def test_process_incident_analysis_job_by_id_rejects_wrong_job_type(db_session, tmp_path):
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type="repository_connection",
        resource_id="repo-123",
    )

    with pytest.raises(IncidentAnalysisWorkerError, match="not an incident analysis"):
        process_incident_analysis_job_by_id(
            db=db_session,
            runtime_paths=runtime_paths_for(tmp_path),
            job_id=job.id,
        )


def test_worker_main_rejects_invalid_argument_combinations():
    assert main(["--job-id", "job-123", "--loop"]) == 1
    assert main(["--interval-seconds", "0"]) == 1
    assert main(["--max-iterations", "0"]) == 1
