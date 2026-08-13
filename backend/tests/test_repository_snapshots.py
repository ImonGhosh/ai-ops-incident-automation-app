from sqlalchemy import inspect

from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.job_service import (
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
)
from app.services.repository_snapshot_service import (
    SNAPSHOT_STATUS_COMPLETED,
    SNAPSHOT_STATUS_FAILED,
    SNAPSHOT_STATUS_SYNCING,
    create_repository_snapshot,
    get_latest_successful_repository_snapshot,
    get_repository_snapshot,
    get_repository_snapshot_by_commit,
    mark_repository_snapshot_completed,
    mark_repository_snapshot_failed,
)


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


def test_repository_snapshot_table_is_created(db_session):
    columns = {
        column["name"]
        for column in inspect(db_session.bind).get_columns("repository_snapshots")
    }

    assert {
        "id",
        "repository_connection_id",
        "branch",
        "commit_sha",
        "local_path",
        "status",
        "job_id",
        "completed_at",
        "error_message",
        "created_at",
        "updated_at",
    }.issubset(columns)


def test_repository_snapshot_metadata_can_be_created_and_completed(db_session):
    repository = create_repository(db_session)
    job = create_repo_sync_job(db_session, repository.id)

    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch=repository.default_branch,
        job_id=job.id,
    )

    assert snapshot.status == SNAPSHOT_STATUS_SYNCING
    assert snapshot.repository_connection_id == repository.id
    assert snapshot.branch == "main"
    assert snapshot.job_id == job.id
    assert snapshot.commit_sha is None
    assert snapshot.local_path is None

    completed = mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha="a" * 40,
        local_path="runtime/repos/repo-id/snapshots/" + ("a" * 40),
    )

    persisted = get_repository_snapshot(db_session, completed.id)
    by_commit = get_repository_snapshot_by_commit(db_session, repository.id, "a" * 40)
    latest = get_latest_successful_repository_snapshot(db_session, repository.id)

    assert persisted is not None
    assert persisted.status == SNAPSHOT_STATUS_COMPLETED
    assert persisted.completed_at is not None
    assert persisted.error_message is None
    assert by_commit is not None
    assert by_commit.id == completed.id
    assert latest is not None
    assert latest.id == completed.id


def test_failed_snapshot_does_not_replace_latest_successful_snapshot(db_session):
    repository = create_repository(db_session)
    successful_job = create_repo_sync_job(db_session, repository.id)
    failed_job = create_repo_sync_job(db_session, repository.id)

    successful_snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
        job_id=successful_job.id,
    )
    successful_snapshot = mark_repository_snapshot_completed(
        db_session,
        successful_snapshot,
        branch="main",
        commit_sha="b" * 40,
        local_path="runtime/repos/repo-id/snapshots/" + ("b" * 40),
    )

    failed_snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
        job_id=failed_job.id,
    )
    failed_snapshot = mark_repository_snapshot_failed(
        db_session,
        failed_snapshot,
        "repository not found",
    )

    latest = get_latest_successful_repository_snapshot(db_session, repository.id)

    assert failed_snapshot.status == SNAPSHOT_STATUS_FAILED
    assert failed_snapshot.completed_at is not None
    assert failed_snapshot.error_message == "repository not found"
    assert latest is not None
    assert latest.id == successful_snapshot.id
