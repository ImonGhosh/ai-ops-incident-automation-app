from pathlib import Path
import json
import subprocess

import pytest
from sqlalchemy import select

from app.core.runtime_paths import RuntimePaths
from app.db.models import RepositorySnapshot
from app.repositories.git_client import LocalGitClient
from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.job_service import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
    get_job,
)
from app.services.repository_snapshot_service import (
    SNAPSHOT_STATUS_COMPLETED,
    SNAPSHOT_STATUS_FAILED,
    get_latest_successful_repository_snapshot,
)
from app.services.repository_sync_service import (
    RepositorySyncError,
    process_repository_sync_job,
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


def create_source_repository(tmp_path: Path) -> tuple[Path, Path, str]:
    source = tmp_path / "source"
    remote = tmp_path / "remote.git"
    source.mkdir()

    run_git(source, "init", "-b", "main")
    run_git(source, "config", "user.email", "tests@example.com")
    run_git(source, "config", "user.name", "Backend Tests")

    (source / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (source / "app").mkdir()
    (source / "app" / "main.py").write_text("print('hello')\n", encoding="utf-8")
    run_git(source, "add", ".")
    run_git(source, "commit", "-m", "initial commit")
    initial_commit_sha = run_git(source, "rev-parse", "HEAD").lower()

    run_git(tmp_path, "clone", "--bare", str(source), str(remote))
    return source, remote, initial_commit_sha


def commit_and_push_update(source: Path, remote: Path) -> str:
    (source / "app" / "main.py").write_text("print('updated')\n", encoding="utf-8")
    (source / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    run_git(source, "add", ".")
    run_git(source, "commit", "-m", "update app")
    run_git(source, "push", str(remote), "main")
    return run_git(source, "rev-parse", "HEAD").lower()


def create_repository(db_session):
    return create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )


def create_repo_sync_job(db_session, repository_id: str):
    return create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository_id,
        payload={"repository_connection_id": repository_id},
    )


def list_snapshots(db_session) -> list[RepositorySnapshot]:
    return list(db_session.scalars(select(RepositorySnapshot)).all())


def local_clone_url_builder(remote: Path):
    return lambda repository: str(remote)


def test_process_repository_sync_job_creates_worktree_snapshot_and_current_reference(
    db_session,
    tmp_path,
):
    _, remote, expected_commit_sha = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    job = create_repo_sync_job(db_session, repository.id)

    result = process_repository_sync_job(
        db_session,
        runtime_paths,
        job.id,
        repository.id,
        git_client=LocalGitClient(),
        clone_url_builder=local_clone_url_builder(remote),
    )

    persisted_job = get_job(db_session, job.id)
    latest_snapshot = get_latest_successful_repository_snapshot(
        db_session,
        repository.id,
    )
    current_reference = json.loads(
        result.current_reference_path.read_text(encoding="utf-8")
    )

    assert persisted_job is not None
    assert persisted_job.status == JOB_STATUS_COMPLETED
    assert result.commit_sha == expected_commit_sha
    assert result.branch == "main"
    assert result.snapshot_path.is_dir()
    assert (result.snapshot_path / "README.md").read_text(encoding="utf-8") == (
        "# Demo Repo\n"
    )
    assert not (result.snapshot_path / ".git").exists()
    assert latest_snapshot is not None
    assert latest_snapshot.id == result.snapshot_id
    assert latest_snapshot.status == SNAPSHOT_STATUS_COMPLETED
    assert latest_snapshot.commit_sha == expected_commit_sha
    assert latest_snapshot.local_path == str(result.snapshot_path)
    assert current_reference == {
        "commit_sha": expected_commit_sha,
        "snapshot_path": str(result.snapshot_path),
    }


def test_process_repository_sync_job_reuses_existing_snapshot_for_same_commit(
    db_session,
    tmp_path,
):
    _, remote, expected_commit_sha = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    first_job = create_repo_sync_job(db_session, repository.id)
    second_job = create_repo_sync_job(db_session, repository.id)

    first_result = process_repository_sync_job(
        db_session,
        runtime_paths,
        first_job.id,
        repository.id,
        clone_url_builder=local_clone_url_builder(remote),
    )
    second_result = process_repository_sync_job(
        db_session,
        runtime_paths,
        second_job.id,
        repository.id,
        clone_url_builder=local_clone_url_builder(remote),
    )

    persisted_second_job = get_job(db_session, second_job.id)
    snapshots = list_snapshots(db_session)

    assert persisted_second_job is not None
    assert persisted_second_job.status == JOB_STATUS_COMPLETED
    assert first_result.commit_sha == expected_commit_sha
    assert second_result.commit_sha == expected_commit_sha
    assert second_result.snapshot_id == first_result.snapshot_id
    assert second_result.snapshot_path == first_result.snapshot_path
    assert len(snapshots) == 1


def test_process_repository_sync_job_updates_current_after_new_commit(
    db_session,
    tmp_path,
):
    source, remote, first_commit_sha = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    first_job = create_repo_sync_job(db_session, repository.id)
    second_job = create_repo_sync_job(db_session, repository.id)

    first_result = process_repository_sync_job(
        db_session,
        runtime_paths,
        first_job.id,
        repository.id,
        clone_url_builder=local_clone_url_builder(remote),
    )
    second_commit_sha = commit_and_push_update(source, remote)
    second_result = process_repository_sync_job(
        db_session,
        runtime_paths,
        second_job.id,
        repository.id,
        clone_url_builder=local_clone_url_builder(remote),
    )
    current_reference = json.loads(
        second_result.current_reference_path.read_text(encoding="utf-8")
    )

    assert first_result.commit_sha == first_commit_sha
    assert second_result.commit_sha == second_commit_sha
    assert first_result.snapshot_path.is_dir()
    assert second_result.snapshot_path.is_dir()
    assert current_reference["commit_sha"] == second_commit_sha
    assert current_reference["snapshot_path"] == str(second_result.snapshot_path)
    assert len(list_snapshots(db_session)) == 2


def test_process_repository_sync_job_marks_job_and_snapshot_failed_without_current(
    db_session,
    tmp_path,
):
    _, remote, _ = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    repository.default_branch = "missing-branch"
    db_session.add(repository)
    db_session.commit()
    job = create_repo_sync_job(db_session, repository.id)

    with pytest.raises(RepositorySyncError):
        process_repository_sync_job(
            db_session,
            runtime_paths,
            job.id,
            repository.id,
            clone_url_builder=local_clone_url_builder(remote),
        )

    persisted_job = get_job(db_session, job.id)
    snapshots = list_snapshots(db_session)

    assert persisted_job is not None
    assert persisted_job.status == JOB_STATUS_FAILED
    assert persisted_job.error_message is not None
    assert len(snapshots) == 1
    assert snapshots[0].status == SNAPSHOT_STATUS_FAILED
    assert snapshots[0].error_message is not None
    assert not (runtime_paths.repos / repository.id / "current").exists()


def test_failed_resync_preserves_previous_current_reference(db_session, tmp_path):
    _, remote, first_commit_sha = create_source_repository(tmp_path)
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    first_job = create_repo_sync_job(db_session, repository.id)
    failed_job = create_repo_sync_job(db_session, repository.id)

    first_result = process_repository_sync_job(
        db_session,
        runtime_paths,
        first_job.id,
        repository.id,
        clone_url_builder=local_clone_url_builder(remote),
    )
    repository.default_branch = "missing-branch"
    db_session.add(repository)
    db_session.commit()

    with pytest.raises(RepositorySyncError):
        process_repository_sync_job(
            db_session,
            runtime_paths,
            failed_job.id,
            repository.id,
            clone_url_builder=local_clone_url_builder(remote),
        )
    current_reference = json.loads(
        first_result.current_reference_path.read_text(encoding="utf-8")
    )
    persisted_failed_job = get_job(db_session, failed_job.id)
    latest_snapshot = get_latest_successful_repository_snapshot(
        db_session,
        repository.id,
    )

    assert persisted_failed_job is not None
    assert persisted_failed_job.status == JOB_STATUS_FAILED
    assert current_reference["commit_sha"] == first_commit_sha
    assert current_reference["snapshot_path"] == str(first_result.snapshot_path)
    assert latest_snapshot is not None
    assert latest_snapshot.id == first_result.snapshot_id
