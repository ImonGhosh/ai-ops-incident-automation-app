from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Job, RepositoryConnection
from app.queue.messages import build_repo_sync_requested_message
from app.repositories.git_client import LocalGitClient
from app.services.job_service import (
    JOB_STATUS_QUEUED,
    JOB_STATUS_RUNNING,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
    mark_job_failed,
    store_sqs_message_id,
)
from app.services.queue_service import get_queue_service
from app.services.repository_snapshot_service import (
    get_latest_successful_repository_snapshot,
)
from app.services.repository_sync_service import build_default_clone_url


RepositoryCloneUrlBuilder = Callable[[RepositoryConnection], str]
WATCH_TRIGGER_COMMIT_WATCHER = "commit_watcher"


class RepositoryRemoteHeadClient(Protocol):
    def remote_branch_head_sha(self, clone_url: str, branch: str) -> str:
        ...


class RepositorySyncQueue(Protocol):
    def send_message(self, payload: dict) -> str:
        ...


WATCH_STATUS_NO_REPOSITORY = "no_repository"
WATCH_STATUS_CURRENT = "current"
WATCH_STATUS_SYNC_REQUIRED = "sync_required"
WATCH_STATUS_SYNC_ALREADY_ACTIVE = "sync_already_active"
WATCH_STATUS_SYNC_QUEUED = "sync_queued"
WATCH_STATUS_FAILED = "failed"

WATCH_TERMINAL_STATUSES = {
    WATCH_STATUS_NO_REPOSITORY,
    WATCH_STATUS_CURRENT,
    WATCH_STATUS_SYNC_ALREADY_ACTIVE,
    WATCH_STATUS_SYNC_QUEUED,
    WATCH_STATUS_FAILED,
}


@dataclass(frozen=True)
class RepositoryCommitWatchResult:
    status: str
    repository_connection_id: str | None = None
    repository_name: str | None = None
    owner: str | None = None
    repo: str | None = None
    branch: str | None = None
    latest_snapshot_commit_sha: str | None = None
    remote_commit_sha: str | None = None
    sync_job_id: str | None = None
    active_sync_job_id: str | None = None
    error_message: str | None = None

    @property
    def sync_queued(self) -> bool:
        return self.status == WATCH_STATUS_SYNC_QUEUED and self.sync_job_id is not None

    @property
    def sync_needed(self) -> bool:
        return self.status in {
            WATCH_STATUS_SYNC_REQUIRED,
            WATCH_STATUS_SYNC_QUEUED,
        }

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "repository_connection_id": self.repository_connection_id,
            "repository_name": self.repository_name,
            "owner": self.owner,
            "repo": self.repo,
            "branch": self.branch,
            "latest_snapshot_commit_sha": self.latest_snapshot_commit_sha,
            "remote_commit_sha": self.remote_commit_sha,
            "sync_job_id": self.sync_job_id,
            "active_sync_job_id": self.active_sync_job_id,
            "error_message": self.error_message,
            "sync_needed": self.sync_needed,
            "sync_queued": self.sync_queued,
        }


@dataclass(frozen=True)
class RepositoryCommitWatcherRunResult:
    checked_count: int
    results: list[RepositoryCommitWatchResult] = field(default_factory=list)

    @property
    def queued_count(self) -> int:
        return sum(1 for result in self.results if result.sync_queued)

    @property
    def failed_count(self) -> int:
        return sum(
            1 for result in self.results if result.status == WATCH_STATUS_FAILED
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "checked_count": self.checked_count,
            "queued_count": self.queued_count,
            "failed_count": self.failed_count,
            "results": [result.to_dict() for result in self.results],
        }


def resolve_active_repository_connection(
    db: Session,
) -> RepositoryConnection | None:
    statement = (
        select(RepositoryConnection)
        .where(
            RepositoryConnection.provider == "github",
            RepositoryConnection.connection_status == "configured",
        )
        .order_by(
            RepositoryConnection.created_at.desc(),
            RepositoryConnection.id.desc(),
        )
        .limit(1)
    )
    return db.scalars(statement).first()


def scan_repository_connection(
    db: Session,
    repository: RepositoryConnection,
    git_client: RepositoryRemoteHeadClient | None = None,
    clone_url_builder: RepositoryCloneUrlBuilder = build_default_clone_url,
    queue_service: RepositorySyncQueue | None = None,
    queue_sync: bool = True,
) -> RepositoryCommitWatchResult:
    client = git_client or LocalGitClient()

    try:
        clone_url = clone_url_builder(repository)
        remote_commit_sha = client.remote_branch_head_sha(
            clone_url,
            repository.default_branch,
        )
    except Exception as exc:
        return build_repository_commit_watch_result(
            repository,
            status=WATCH_STATUS_FAILED,
            error_message=str(exc),
        )

    latest_snapshot = get_latest_successful_repository_snapshot(db, repository.id)
    latest_snapshot_commit_sha = (
        latest_snapshot.commit_sha.lower()
        if latest_snapshot is not None and latest_snapshot.commit_sha is not None
        else None
    )

    if latest_snapshot_commit_sha == remote_commit_sha:
        return build_repository_commit_watch_result(
            repository,
            status=WATCH_STATUS_CURRENT,
            latest_snapshot_commit_sha=latest_snapshot_commit_sha,
            remote_commit_sha=remote_commit_sha,
        )

    active_sync_job = get_active_repository_sync_job(db, repository.id)
    if active_sync_job is not None:
        return build_repository_commit_watch_result(
            repository,
            status=WATCH_STATUS_SYNC_ALREADY_ACTIVE,
            latest_snapshot_commit_sha=latest_snapshot_commit_sha,
            remote_commit_sha=remote_commit_sha,
            active_sync_job_id=active_sync_job.id,
        )

    if not queue_sync:
        return build_repository_commit_watch_result(
            repository,
            status=WATCH_STATUS_SYNC_REQUIRED,
            latest_snapshot_commit_sha=latest_snapshot_commit_sha,
            remote_commit_sha=remote_commit_sha,
        )

    try:
        sync_job = queue_repository_sync_job(
            db,
            repository,
            remote_commit_sha=remote_commit_sha,
            queue_service=queue_service,
        )
    except Exception as exc:
        return build_repository_commit_watch_result(
            repository,
            status=WATCH_STATUS_FAILED,
            latest_snapshot_commit_sha=latest_snapshot_commit_sha,
            remote_commit_sha=remote_commit_sha,
            error_message=str(exc),
        )

    return build_repository_commit_watch_result(
        repository,
        status=WATCH_STATUS_SYNC_QUEUED,
        latest_snapshot_commit_sha=latest_snapshot_commit_sha,
        remote_commit_sha=remote_commit_sha,
        sync_job_id=sync_job.id,
    )


def build_repository_commit_watch_result(
    repository: RepositoryConnection,
    *,
    status: str,
    latest_snapshot_commit_sha: str | None = None,
    remote_commit_sha: str | None = None,
    sync_job_id: str | None = None,
    active_sync_job_id: str | None = None,
    error_message: str | None = None,
) -> RepositoryCommitWatchResult:
    return RepositoryCommitWatchResult(
        status=status,
        repository_connection_id=repository.id,
        repository_name=repository.name,
        owner=repository.owner,
        repo=repository.repo,
        branch=repository.default_branch,
        latest_snapshot_commit_sha=latest_snapshot_commit_sha,
        remote_commit_sha=remote_commit_sha,
        sync_job_id=sync_job_id,
        active_sync_job_id=active_sync_job_id,
        error_message=error_message,
    )


def get_active_repository_sync_job(
    db: Session,
    repository_connection_id: str,
) -> Job | None:
    statement = (
        select(Job)
        .where(
            Job.job_type == JOB_TYPE_REPO_SYNC,
            Job.resource_type == RESOURCE_TYPE_REPOSITORY_CONNECTION,
            Job.resource_id == repository_connection_id,
            Job.status.in_({JOB_STATUS_QUEUED, JOB_STATUS_RUNNING}),
        )
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(1)
    )
    return db.scalars(statement).first()


def queue_repository_sync_job(
    db: Session,
    repository: RepositoryConnection,
    *,
    remote_commit_sha: str,
    queue_service: RepositorySyncQueue | None = None,
) -> Job:
    job = create_queued_job(
        db,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository.id,
        payload={
            "repository_connection_id": repository.id,
            "trigger": WATCH_TRIGGER_COMMIT_WATCHER,
            "detected_commit_sha": remote_commit_sha,
            "branch": repository.default_branch,
        },
    )
    message = build_repo_sync_requested_message(
        job_id=job.id,
        repository_connection_id=repository.id,
    )
    sender = queue_service or get_queue_service()

    try:
        sqs_message_id = sender.send_message(message)
    except Exception as exc:
        mark_job_failed(db, job, str(exc))
        raise

    store_sqs_message_id(db, job, sqs_message_id)
    repository.last_sync_job_id = job.id
    db.add(repository)
    db.commit()
    db.refresh(repository)
    db.refresh(job)
    return job
