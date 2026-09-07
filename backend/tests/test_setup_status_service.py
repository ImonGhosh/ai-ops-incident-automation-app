from pathlib import Path

from app.core.config import Settings
from app.schemas.connections import GitHubConnectionCreate, LokiConnectionCreate
from app.services.connection_service import create_github_connection, create_loki_connection
from app.services.job_service import (
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
    mark_job_completed,
)
from app.services.repository_snapshot_service import (
    create_repository_snapshot,
    mark_repository_snapshot_completed,
)
from app.services.setup_status_service import build_setup_status


def test_setup_status_reports_empty_local_readiness(db_session):
    status = build_setup_status(db_session, Settings(env_values={}))

    assert status.github_connection_count == 0
    assert status.loki_connection_count == 0
    assert status.repository is None
    assert status.loki is None
    assert status.latest_repo_sync_job is None
    assert status.latest_repository_snapshot is None
    assert status.readiness.backend_ready is True
    assert status.readiness.repository_configured is False
    assert status.readiness.loki_configured is False
    assert status.readiness.repository_synced is False
    assert status.readiness.detection_ready is False
    assert status.readiness.analysis_ready is False
    assert status.readiness.delivery_ready is False
    assert status.readiness.full_workflow_ready is False
    assert status.worker_automation.execution_mode == "terminal_driven"
    assert status.worker_automation.ui_controls_workers is False
    assert status.worker_automation.required_workers == [
        "repo_sync_worker",
        "loki_detection_worker",
        "incident_analysis_worker",
        "incident_delivery_worker",
    ]


def test_setup_status_reports_configured_worker_mode(db_session):
    status = build_setup_status(
        db_session,
        Settings(env_values={"WORKER_MODE": "cloud"}),
    )

    assert status.worker_automation.execution_mode == "cloud"


def test_setup_status_reports_ready_local_workflow(db_session, tmp_path):
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
            default_branch="main",
        ),
    )
    loki = create_loki_connection(
        db_session,
        LokiConnectionCreate(
            name="Local Loki",
            base_url="http://localhost:3100",
            default_query='{app="orders"}',
            default_detection_mode="query_only",
            environment="local",
        ),
    )
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository.id,
        payload={"repository_connection_id": repository.id},
    )
    repository.last_sync_job_id = job.id
    db_session.add(repository)
    db_session.commit()
    mark_job_completed(db_session, job)

    snapshot_path = tmp_path / "snapshot"
    snapshot_path.mkdir()
    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
        job_id=job.id,
    )
    snapshot = mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha="a" * 40,
        local_path=str(snapshot_path),
    )
    settings = Settings(
        env_values={
            "AGENT_MODEL_API_KEY": "agent-secret",
            "LOKI_USERNAME": "loki-user",
            "LOKI_TOKEN": "loki-secret",
            "SLACK_CHANNEL_ID": "C012345",
            "TICKET_REPOSITORY": "owner/repo",
        }
    )

    status = build_setup_status(db_session, settings)

    assert status.github_connection_count == 1
    assert status.loki_connection_count == 1
    assert status.repository is not None
    assert status.repository.id == repository.id
    assert status.repository.last_sync_job_id == job.id
    assert status.loki is not None
    assert status.loki.id == loki.id
    assert status.loki.default_detection_mode == "query_only"
    assert status.latest_repo_sync_job is not None
    assert status.latest_repo_sync_job.status == "completed"
    assert status.latest_repository_snapshot is not None
    assert status.latest_repository_snapshot.id == snapshot.id
    assert status.latest_repository_snapshot.commit_sha == "a" * 40
    assert status.slack.configured is True
    assert status.slack.target == "C012345"
    assert status.ticket.configured is True
    assert status.ticket.target == "owner/repo"
    assert status.readiness.repository_configured is True
    assert status.readiness.loki_configured is True
    assert status.readiness.repository_synced is True
    assert status.readiness.repository_snapshot_files_available is True
    assert status.readiness.detection_ready is True
    assert status.readiness.analysis_ready is True
    assert status.readiness.delivery_ready is True
    assert status.readiness.full_workflow_ready is True


def test_setup_status_does_not_serialize_secret_settings(db_session):
    settings = Settings(
        env_values={
            "AGENT_MODEL_API_KEY": "agent-secret",
            "LOKI_USERNAME": "loki-user",
            "LOKI_TOKEN": "loki-secret",
            "SLACK_DELIVERY_MODE": "real",
            "SLACK_BOT_TOKEN": "slack-secret",
            "SLACK_CHANNEL_ID": "C012345",
            "TICKET_DELIVERY_MODE": "real",
            "TICKET_REPOSITORY": "owner/repo",
            "TICKET_API_TOKEN": "ticket-secret",
        }
    )

    serialized = build_setup_status(db_session, settings).model_dump(mode="json")
    serialized_text = str(serialized)

    assert "agent-secret" not in serialized_text
    assert "loki-secret" not in serialized_text
    assert "slack-secret" not in serialized_text
    assert "ticket-secret" not in serialized_text
    assert "loki-user" not in serialized_text


def test_setup_status_hides_snapshot_local_path(db_session, tmp_path):
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )
    snapshot_path = tmp_path / "snapshot"
    snapshot_path.mkdir()
    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
    )
    mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha="b" * 40,
        local_path=str(snapshot_path),
    )

    serialized = build_setup_status(
        db_session,
        Settings(env_values={}),
    ).model_dump(mode="json")

    assert str(Path(snapshot_path)) not in str(serialized)
    assert serialized["readiness"]["repository_snapshot_files_available"] is True
