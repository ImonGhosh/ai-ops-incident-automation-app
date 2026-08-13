from pathlib import Path
import subprocess

import pytest

from app.core.runtime_paths import RuntimePaths
from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.job_service import (
    JOB_STATUS_COMPLETED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
    get_job,
)
from app.workers.repo_sync_worker import (
    RepoSyncWorkerError,
    process_repo_sync_job_by_id,
)


def run_git(cwd: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        check=False,
        text=True,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise AssertionError(f"git {' '.join(args)} failed: {detail}")
    return completed.stdout.strip()


def create_source_repository(tmp_path: Path) -> tuple[Path, str]:
    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    source.mkdir()

    run_git(source, "init", "-b", "main")
    run_git(source, "config", "user.email", "tests@example.com")
    run_git(source, "config", "user.name", "Backend Tests")

    (source / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    run_git(source, "add", ".")
    run_git(source, "commit", "-m", "initial commit")
    commit_sha = run_git(source, "rev-parse", "HEAD").lower()
    run_git(tmp_path, "clone", "--bare", str(source), str(remote))
    return remote, commit_sha


def create_repository(db_session):
    return create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )


def local_clone_url_builder(remote: Path):
    return lambda repository: str(remote)


def test_process_repo_sync_job_by_id_processes_queued_job(db_session, tmp_path):
    remote, expected_commit_sha = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository.id,
        payload={"repository_connection_id": repository.id},
    )

    result = process_repo_sync_job_by_id(
        db_session,
        runtime_paths,
        job.id,
        clone_url_builder=local_clone_url_builder(remote),
    )
    persisted_job = get_job(db_session, job.id)

    assert persisted_job is not None
    assert persisted_job.status == JOB_STATUS_COMPLETED
    assert result.repository_connection_id == repository.id
    assert result.job_id == job.id
    assert result.commit_sha == expected_commit_sha
    assert result.snapshot_path.is_dir()
    assert result.current_reference_path.is_file()


def test_process_repo_sync_job_by_id_can_read_repository_id_from_payload(
    db_session,
    tmp_path,
):
    remote, expected_commit_sha = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=None,
        payload={"repository_connection_id": repository.id},
    )

    result = process_repo_sync_job_by_id(
        db_session,
        runtime_paths,
        job.id,
        clone_url_builder=local_clone_url_builder(remote),
    )

    assert result.repository_connection_id == repository.id
    assert result.commit_sha == expected_commit_sha


def test_process_repo_sync_job_by_id_rejects_missing_job(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(RepoSyncWorkerError, match="not found"):
        process_repo_sync_job_by_id(db_session, runtime_paths, "missing-job")


def test_process_repo_sync_job_by_id_rejects_wrong_job_type(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id="repo-id",
        payload={"repository_connection_id": "repo-id"},
    )

    with pytest.raises(RepoSyncWorkerError, match="not a repo sync job"):
        process_repo_sync_job_by_id(db_session, runtime_paths, job.id)


def test_process_repo_sync_job_by_id_rejects_invalid_payload_json(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    job = create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=None,
        payload=None,
    )
    job.payload_json = "{not-json"
    db_session.add(job)
    db_session.commit()

    with pytest.raises(RepoSyncWorkerError, match="not valid JSON"):
        process_repo_sync_job_by_id(db_session, runtime_paths, job.id)
