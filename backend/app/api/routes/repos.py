from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.queue.messages import build_repo_sync_requested_message
from app.queue.sqs_client import QueueConfigurationError, QueueSendError
from app.schemas.jobs import JobResponse, RepoSyncJobResponse
from app.services.connection_service import get_github_connection
from app.services.job_service import (
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
    get_job,
    mark_job_failed,
    store_sqs_message_id,
)
from app.services.queue_service import QueueService, get_queue_service

router = APIRouter(
    prefix=f"/api/{settings.api_version}/repos",
    tags=["repos"],
)


def _not_found(resource_name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "resource_not_found",
            "message": f"{resource_name} was not found.",
        },
    )


@router.post("/{repo_id}/sync", response_model=RepoSyncJobResponse)
def request_repo_sync(
    repo_id: str,
    db: Session = Depends(get_db),
    queue_service: QueueService = Depends(get_queue_service),
) -> RepoSyncJobResponse:
    repository_connection = get_github_connection(db, repo_id)
    if repository_connection is None:
        raise _not_found("Repository connection")

    job = create_queued_job(
        db,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository_connection.id,
        payload={"repository_connection_id": repository_connection.id},
    )

    message = build_repo_sync_requested_message(
        job_id=job.id,
        repository_connection_id=repository_connection.id,
    )

    try:
        sqs_message_id = queue_service.send_message(message)
    except (QueueConfigurationError, QueueSendError) as exc:
        mark_job_failed(db, job, str(exc))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "queue_send_failed",
                "message": str(exc),
                "job_id": job.id,
            },
        ) from exc

    store_sqs_message_id(db, job, sqs_message_id)
    repository_connection.last_sync_job_id = job.id
    db.add(repository_connection)
    db.commit()

    return RepoSyncJobResponse(
        job_id=job.id,
        status=job.status,
        repository_connection_id=repository_connection.id,
        sqs_message_id=job.sqs_message_id,
    )


@router.get("/{repo_id}/sync-jobs/{job_id}", response_model=JobResponse)
def get_repo_sync_job(
    repo_id: str,
    job_id: str,
    db: Session = Depends(get_db),
) -> JobResponse:
    repository_connection = get_github_connection(db, repo_id)
    if repository_connection is None:
        raise _not_found("Repository connection")

    job = get_job(db, job_id)
    if (
        job is None
        or job.job_type != JOB_TYPE_REPO_SYNC
        or job.resource_type != RESOURCE_TYPE_REPOSITORY_CONNECTION
        or job.resource_id != repository_connection.id
    ):
        raise _not_found("Repository sync job")

    return job
