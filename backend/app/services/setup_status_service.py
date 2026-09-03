from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Job, LogSourceConnection, RepositoryConnection
from app.schemas.setup import (
    SetupDeliveryStatus,
    SetupReadinessStatus,
    SetupStatusResponse,
    SetupWorkerAutomationStatus,
)
from app.services.job_service import (
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
)
from app.services.repository_snapshot_service import (
    get_latest_successful_repository_snapshot,
)
from app.services.runtime_status_service import build_runtime_status


def build_setup_status(db: Session, settings: Settings) -> SetupStatusResponse:
    runtime = build_runtime_status(settings)
    repository = get_latest_repository_connection(db)
    loki = get_latest_loki_connection(db)
    latest_repo_sync_job = get_latest_repo_sync_job(db, repository)
    latest_repository_snapshot = (
        get_latest_successful_repository_snapshot(db, repository.id)
        if repository is not None
        else None
    )

    repository_configured = (
        repository is not None and repository.connection_status == "configured"
    )
    loki_configured = loki is not None and loki.connection_status == "configured"
    repository_synced = latest_repository_snapshot is not None
    snapshot_files_available = repository_snapshot_files_available(
        latest_repository_snapshot.local_path if latest_repository_snapshot else None
    )
    backend_ready = runtime.queue_configured and runtime.storage_configured
    detection_ready = (
        backend_ready and loki_configured and runtime.loki_credentials_configured
    )
    analysis_ready = (
        backend_ready
        and repository_configured
        and repository_synced
        and snapshot_files_available
        and runtime.agent_configured
    )
    delivery_ready = runtime.slack_configured and runtime.ticket_configured

    return SetupStatusResponse(
        runtime=runtime,
        github_connection_count=count_rows(db, RepositoryConnection),
        loki_connection_count=count_rows(db, LogSourceConnection),
        repository=repository,
        loki=loki,
        latest_repo_sync_job=latest_repo_sync_job,
        latest_repository_snapshot=latest_repository_snapshot,
        slack=SetupDeliveryStatus(
            delivery_type="slack",
            mode=settings.slack_delivery_mode,
            configured=runtime.slack_configured,
            provider="slack",
            target=settings.slack_channel_id,
        ),
        ticket=SetupDeliveryStatus(
            delivery_type="ticket",
            mode=settings.ticket_delivery_mode,
            configured=runtime.ticket_configured,
            provider=settings.ticket_provider,
            target=resolve_ticket_target(settings),
        ),
        readiness=SetupReadinessStatus(
            backend_ready=backend_ready,
            repository_configured=repository_configured,
            loki_configured=loki_configured,
            loki_credentials_configured=runtime.loki_credentials_configured,
            repository_synced=repository_synced,
            repository_snapshot_files_available=snapshot_files_available,
            detection_ready=detection_ready,
            analysis_ready=analysis_ready,
            delivery_ready=delivery_ready,
            full_workflow_ready=detection_ready and analysis_ready and delivery_ready,
        ),
        worker_automation=SetupWorkerAutomationStatus(
            execution_mode=settings.worker_mode,
            ui_controls_workers=False,
            required_workers=[
                "repo_sync_worker",
                "loki_detection_worker",
                "incident_analysis_worker",
                "incident_delivery_worker",
            ],
            automated_loki_detection_supported=True,
        ),
    )


def count_rows(db: Session, model: type) -> int:
    return int(db.scalar(select(func.count()).select_from(model)) or 0)


def get_latest_repository_connection(db: Session) -> RepositoryConnection | None:
    statement = (
        select(RepositoryConnection)
        .order_by(RepositoryConnection.created_at.desc())
        .limit(1)
    )
    return db.scalars(statement).first()


def get_latest_loki_connection(db: Session) -> LogSourceConnection | None:
    statement = (
        select(LogSourceConnection)
        .order_by(LogSourceConnection.created_at.desc())
        .limit(1)
    )
    return db.scalars(statement).first()


def get_latest_repo_sync_job(
    db: Session,
    repository: RepositoryConnection | None,
) -> Job | None:
    if repository is None:
        return None

    if repository.last_sync_job_id:
        job = db.get(Job, repository.last_sync_job_id)
        if job is not None:
            return job

    statement = (
        select(Job)
        .where(
            Job.job_type == JOB_TYPE_REPO_SYNC,
            Job.resource_type == RESOURCE_TYPE_REPOSITORY_CONNECTION,
            Job.resource_id == repository.id,
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    return db.scalars(statement).first()


def repository_snapshot_files_available(local_path: str | None) -> bool:
    if not local_path:
        return False
    return Path(local_path).exists()


def resolve_ticket_target(settings: Settings) -> str | None:
    if settings.ticket_provider == "github":
        return settings.ticket_repository
    return settings.ticket_project_key
