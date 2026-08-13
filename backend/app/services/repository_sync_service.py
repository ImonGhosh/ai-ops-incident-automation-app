from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import json

from sqlalchemy.orm import Session

from app.core.runtime_paths import RuntimePaths
from app.db.models import RepositoryConnection, RepositorySnapshot
from app.repositories.git_client import LocalGitClient, build_github_clone_url
from app.repositories.workspace import get_repository_workspace_paths
from app.services.connection_service import get_github_connection
from app.services.job_service import (
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    get_job,
    mark_job_completed,
    mark_job_failed,
    mark_job_running,
)
from app.services.repository_snapshot_service import (
    SNAPSHOT_STATUS_COMPLETED,
    create_repository_snapshot,
    get_repository_snapshot_by_commit,
    mark_repository_snapshot_completed,
    mark_repository_snapshot_failed,
)

CloneUrlBuilder = Callable[[RepositoryConnection], str]


class RepositorySyncError(RuntimeError):
    """Raised when a repository sync job cannot be processed."""


@dataclass(frozen=True)
class RepositorySyncResult:
    repository_connection_id: str
    job_id: str
    branch: str
    commit_sha: str
    snapshot_id: str
    snapshot_path: Path
    current_reference_path: Path


def build_default_clone_url(repository: RepositoryConnection) -> str:
    if repository.provider != "github":
        raise RepositorySyncError(
            f"Unsupported repository provider: {repository.provider}"
        )
    return build_github_clone_url(repository.owner, repository.repo)


def process_repository_sync_job(
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str,
    repository_connection_id: str,
    git_client: LocalGitClient | None = None,
    clone_url_builder: CloneUrlBuilder = build_default_clone_url,
) -> RepositorySyncResult:
    repository = get_github_connection(db, repository_connection_id)
    if repository is None:
        raise RepositorySyncError("Repository connection was not found.")

    job = get_job(db, job_id)
    if job is None:
        raise RepositorySyncError("Repository sync job was not found.")
    if job.job_type != JOB_TYPE_REPO_SYNC:
        raise RepositorySyncError("Job does not belong to this repository sync.")
    if job.resource_type not in {None, RESOURCE_TYPE_REPOSITORY_CONNECTION}:
        raise RepositorySyncError("Job does not belong to this repository sync.")
    if job.resource_id is not None and job.resource_id != repository.id:
        raise RepositorySyncError("Job does not belong to this repository sync.")

    client = git_client or LocalGitClient()
    branch = repository.default_branch
    snapshot: RepositorySnapshot | None = None

    mark_job_running(db, job)

    try:
        workspace_paths = get_repository_workspace_paths(runtime_paths, repository.id)
        workspace_paths.ensure_directories()

        clone_url = clone_url_builder(repository)
        commit_sha = client.sync_worktree(clone_url, workspace_paths.worktree, branch)
        snapshot_path = workspace_paths.snapshot_path(commit_sha)

        existing_snapshot = get_repository_snapshot_by_commit(
            db,
            repository.id,
            commit_sha,
        )
        if (
            existing_snapshot is not None
            and existing_snapshot.status == SNAPSHOT_STATUS_COMPLETED
        ):
            snapshot = existing_snapshot
        else:
            snapshot = create_repository_snapshot(
                db,
                repository_connection_id=repository.id,
                branch=branch,
                job_id=job.id,
            )
            client.export_snapshot(workspace_paths.worktree, snapshot_path)
            snapshot = mark_repository_snapshot_completed(
                db,
                snapshot,
                branch=branch,
                commit_sha=commit_sha,
                local_path=str(snapshot_path),
            )

        write_current_snapshot_reference(
            workspace_paths.current,
            commit_sha=commit_sha,
            snapshot_path=snapshot_path,
        )
        mark_job_completed(db, job)

        return RepositorySyncResult(
            repository_connection_id=repository.id,
            job_id=job.id,
            branch=branch,
            commit_sha=commit_sha,
            snapshot_id=snapshot.id,
            snapshot_path=snapshot_path,
            current_reference_path=workspace_paths.current,
        )
    except Exception as exc:
        error_message = str(exc)
        if snapshot is not None and snapshot.status != SNAPSHOT_STATUS_COMPLETED:
            mark_repository_snapshot_failed(db, snapshot, error_message)
        elif snapshot is None:
            failed_snapshot = create_repository_snapshot(
                db,
                repository_connection_id=repository.id,
                branch=branch,
                job_id=job.id,
            )
            mark_repository_snapshot_failed(db, failed_snapshot, error_message)

        mark_job_failed(db, job, error_message)
        raise RepositorySyncError(error_message) from exc


def write_current_snapshot_reference(
    current_reference_path: Path,
    commit_sha: str,
    snapshot_path: Path,
) -> None:
    current_reference_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "commit_sha": commit_sha,
        "snapshot_path": str(snapshot_path),
    }
    temporary_path = current_reference_path.with_name(
        f"{current_reference_path.name}.tmp"
    )
    temporary_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(current_reference_path)
