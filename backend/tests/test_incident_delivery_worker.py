from pathlib import Path

import pytest

from app.agents.artifacts import write_incident_analysis_output
from app.agents.models import AnalysisEvidenceItem, IncidentAnalysisOutput
from app.core.config import Settings
from app.core.runtime_paths import RuntimePaths
from app.db.models import Incident
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_SENT,
    DELIVERY_TYPE_SLACK,
    DeliveryAttemptResult,
    IncidentDeliveryServiceResult,
)
from app.services.job_service import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    JOB_TYPE_INCIDENT_DELIVERY,
    RESOURCE_TYPE_INCIDENT,
    create_queued_job,
    mark_job_completed,
)
from app.workers import incident_delivery_worker
from app.workers.incident_delivery_worker import (
    IncidentDeliveryWorkerError,
    delivery_flags_from_job,
    get_next_queued_incident_delivery_job,
    load_incident_analysis,
    main,
    process_incident_delivery_job_by_id,
    run_incident_delivery_once,
)


def runtime_paths_for(tmp_path: Path) -> RuntimePaths:
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    return runtime_paths


def settings_for_delivery() -> Settings:
    return Settings(
        env_values={
            "SLACK_CHANNEL_ID": "C123456",
            "TICKET_PROVIDER": "github",
            "TICKET_REPOSITORY": "owner/repo",
        }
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


def write_analysis(runtime_paths: RuntimePaths, incident_id: str) -> Path:
    return write_incident_analysis_output(runtime_paths, build_analysis(incident_id))


def build_delivery_result(
    incident_id: str,
    *,
    status: str = DELIVERY_STATUS_SENT,
) -> IncidentDeliveryServiceResult:
    return IncidentDeliveryServiceResult(
        incident_id=incident_id,
        attempts=[
            DeliveryAttemptResult(
                delivery_type=DELIVERY_TYPE_SLACK,
                provider="fake-slack",
                target="C123456",
                status=status,
                idempotency_key=f"{incident_id}:slack:hash",
                analysis_output_hash="hash",
                external_id="message-1" if status == DELIVERY_STATUS_SENT else None,
                error_message="Slack failed." if status == DELIVERY_STATUS_FAILED else None,
            )
        ],
    )


def test_get_next_queued_incident_delivery_job_returns_oldest_queued_job(db_session):
    completed_job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-completed",
    )
    mark_job_completed(db_session, completed_job)
    first_job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-1",
    )
    create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-2",
    )

    assert get_next_queued_incident_delivery_job(db_session).id == first_job.id


def test_run_incident_delivery_once_returns_noop_when_no_queued_jobs(
    db_session,
    tmp_path,
):
    result = run_incident_delivery_once(
        db=db_session,
        runtime_paths=runtime_paths_for(tmp_path),
    )

    assert result.processed is False
    assert "No queued" in result.message


def test_run_incident_delivery_once_ignores_non_delivery_jobs(db_session, tmp_path):
    create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-123",
    )

    result = run_incident_delivery_once(
        db=db_session,
        runtime_paths=runtime_paths_for(tmp_path),
    )

    assert result.processed is False
    assert "No queued" in result.message


def test_run_incident_delivery_once_processes_selected_job(
    db_session,
    tmp_path,
    monkeypatch,
):
    incident = create_incident(db_session)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
    )
    calls = {}

    def fake_process(*, db, runtime_paths, job_id, app_settings=None):
        calls["job_id"] = job_id
        return build_delivery_result(incident.id)

    monkeypatch.setattr(
        incident_delivery_worker,
        "process_incident_delivery_job_by_id",
        fake_process,
    )

    result = run_incident_delivery_once(
        db=db_session,
        runtime_paths=runtime_paths_for(tmp_path),
        job_id=job.id,
    )

    assert result.processed is True
    assert result.result.incident_id == incident.id
    assert calls["job_id"] == job.id
    assert result.to_dict()["sent_count"] == 1


def test_process_incident_delivery_job_by_id_processes_job_and_marks_completed(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_incident(db_session)
    write_analysis(runtime_paths, incident.id)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
        payload={
            "incident_id": incident.id,
            "deliver_slack": True,
            "deliver_ticket": False,
            "force_retry": False,
        },
    )

    result = process_incident_delivery_job_by_id(
        db=db_session,
        runtime_paths=runtime_paths,
        job_id=job.id,
        app_settings=settings_for_delivery(),
    )

    db_session.refresh(job)
    assert result.sent_count == 1
    assert result.failed_count == 0
    assert job.status == JOB_STATUS_COMPLETED


def test_process_incident_delivery_job_by_id_marks_job_failed_for_failed_target(
    db_session,
    tmp_path,
    monkeypatch,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_incident(db_session)
    write_analysis(runtime_paths, incident.id)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
    )

    def fake_delivery(**kwargs):
        return build_delivery_result(incident.id, status=DELIVERY_STATUS_FAILED)

    monkeypatch.setattr(incident_delivery_worker, "process_incident_delivery", fake_delivery)

    result = process_incident_delivery_job_by_id(
        db=db_session,
        runtime_paths=runtime_paths,
        job_id=job.id,
        app_settings=settings_for_delivery(),
    )

    db_session.refresh(job)
    assert result.failed_count == 1
    assert job.status == JOB_STATUS_FAILED
    assert "failed target" in job.error_message


def test_process_incident_delivery_job_by_id_marks_job_failed_for_missing_analysis(
    db_session,
    tmp_path,
):
    runtime_paths = runtime_paths_for(tmp_path)
    incident = create_incident(db_session)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
    )

    with pytest.raises(IncidentDeliveryWorkerError, match="Missing incident analysis"):
        process_incident_delivery_job_by_id(
            db=db_session,
            runtime_paths=runtime_paths,
            job_id=job.id,
            app_settings=settings_for_delivery(),
        )

    db_session.refresh(job)
    assert job.status == JOB_STATUS_FAILED
    assert "Missing incident analysis" in job.error_message


def test_process_incident_delivery_job_by_id_rejects_wrong_job_type(
    db_session,
    tmp_path,
):
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-123",
    )

    with pytest.raises(IncidentDeliveryWorkerError, match="not an incident delivery"):
        process_incident_delivery_job_by_id(
            db=db_session,
            runtime_paths=runtime_paths_for(tmp_path),
            job_id=job.id,
        )


def test_delivery_flags_from_job_reads_payload_defaults_and_overrides(db_session):
    default_job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-123",
    )
    override_job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-123",
        payload={
            "deliver_slack": False,
            "deliver_ticket": True,
            "force_retry": True,
        },
    )

    assert delivery_flags_from_job(default_job) == {
        "deliver_slack": True,
        "deliver_ticket": True,
        "force_retry": False,
    }
    assert delivery_flags_from_job(override_job) == {
        "deliver_slack": False,
        "deliver_ticket": True,
        "force_retry": True,
    }


def test_delivery_flags_from_job_rejects_non_bool_payload(db_session):
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_DELIVERY,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id="incident-123",
        payload={"deliver_slack": "yes"},
    )

    with pytest.raises(IncidentDeliveryWorkerError, match="must be boolean"):
        delivery_flags_from_job(job)


def test_load_incident_analysis_validates_analysis_file(tmp_path):
    runtime_paths = runtime_paths_for(tmp_path)
    write_analysis(runtime_paths, "incident-123")

    analysis = load_incident_analysis(runtime_paths, "incident-123")

    assert analysis.incident_id == "incident-123"
    assert analysis.slack_message == "Incident analyzed."


def test_worker_main_rejects_invalid_argument_combinations():
    assert main(["--job-id", "job-123", "--loop"]) == 1
    assert main(["--interval-seconds", "0"]) == 1
    assert main(["--max-iterations", "0"]) == 1
