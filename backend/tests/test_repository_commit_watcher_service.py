from dataclasses import FrozenInstanceError
import json

import pytest
from sqlalchemy import select

from app.db.models import Job
from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.job_service import (
    JOB_STATUS_FAILED,
    JOB_STATUS_QUEUED,
    JOB_TYPE_REPO_SYNC,
    RESOURCE_TYPE_REPOSITORY_CONNECTION,
    create_queued_job,
    get_job,
    mark_job_running,
)
from app.services.repository_commit_watcher_service import (
    WATCH_STATUS_CURRENT,
    WATCH_STATUS_FAILED,
    WATCH_STATUS_NO_REPOSITORY,
    WATCH_STATUS_SYNC_ALREADY_ACTIVE,
    WATCH_STATUS_SYNC_QUEUED,
    WATCH_STATUS_SYNC_REQUIRED,
    WATCH_TERMINAL_STATUSES,
    WATCH_TRIGGER_COMMIT_WATCHER,
    RepositoryCommitWatcherRunResult,
    RepositoryCommitWatchResult,
    get_active_repository_sync_job,
    queue_repository_sync_job,
    resolve_active_repository_connection,
    scan_repository_connection,
)
from app.services.repository_snapshot_service import (
    create_repository_snapshot,
    mark_repository_snapshot_completed,
)


class FakeRemoteHeadClient:
    def __init__(
        self,
        remote_commit_sha: str = "b" * 40,
        error: Exception | None = None,
    ) -> None:
        self.remote_commit_sha = remote_commit_sha
        self.error = error
        self.calls: list[tuple[str, str]] = []

    def remote_branch_head_sha(self, clone_url: str, branch: str) -> str:
        self.calls.append((clone_url, branch))
        if self.error is not None:
            raise self.error
        return self.remote_commit_sha


class FailingQueueService:
    def send_message(self, payload):
        raise RuntimeError("queue send failed")


def static_clone_url(repository):
    return f"https://example.test/{repository.owner}/{repository.repo}.git"


def create_repository(db_session, repo: str = "demo_order_service"):
    return create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo=repo,
            default_branch="main",
        ),
    )


def create_completed_snapshot(
    db_session,
    repository_id: str,
    commit_sha: str,
    tmp_path,
):
    snapshot_path = tmp_path / f"snapshot-{commit_sha[:8]}"
    snapshot_path.mkdir()
    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository_id,
        branch="main",
    )
    return mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha=commit_sha,
        local_path=str(snapshot_path),
    )


def create_active_sync_job(db_session, repository_id: str):
    return create_queued_job(
        db_session,
        job_type=JOB_TYPE_REPO_SYNC,
        resource_type=RESOURCE_TYPE_REPOSITORY_CONNECTION,
        resource_id=repository_id,
        payload={"repository_connection_id": repository_id},
    )


def test_repository_commit_watch_result_tracks_sync_required_state():
    result = RepositoryCommitWatchResult(
        status=WATCH_STATUS_SYNC_REQUIRED,
        repository_connection_id="repo-123",
        repository_name="Demo Repo",
        owner="local",
        repo="demo_order_service",
        branch="main",
        latest_snapshot_commit_sha="a" * 40,
        remote_commit_sha="b" * 40,
    )

    assert result.sync_needed is True
    assert result.sync_queued is False
    assert result.repository_connection_id == "repo-123"
    assert result.remote_commit_sha == "b" * 40
    assert result.to_dict()["sync_needed"] is True


def test_repository_commit_watch_result_tracks_queued_sync_job():
    result = RepositoryCommitWatchResult(
        status=WATCH_STATUS_SYNC_QUEUED,
        repository_connection_id="repo-123",
        sync_job_id="job-123",
    )

    assert result.sync_needed is True
    assert result.sync_queued is True


def test_repository_commit_watch_result_distinguishes_current_and_active_sync():
    current = RepositoryCommitWatchResult(
        status=WATCH_STATUS_CURRENT,
        latest_snapshot_commit_sha="a" * 40,
        remote_commit_sha="a" * 40,
    )
    active = RepositoryCommitWatchResult(
        status=WATCH_STATUS_SYNC_ALREADY_ACTIVE,
        active_sync_job_id="job-active",
    )

    assert current.sync_needed is False
    assert current.sync_queued is False
    assert active.sync_needed is False
    assert active.sync_queued is False


def test_repository_commit_watch_result_supports_no_repository_and_failure():
    no_repository = RepositoryCommitWatchResult(
        status=WATCH_STATUS_NO_REPOSITORY,
    )
    failed = RepositoryCommitWatchResult(
        status=WATCH_STATUS_FAILED,
        repository_connection_id="repo-123",
        error_message="remote lookup failed",
    )

    assert no_repository.sync_needed is False
    assert failed.sync_needed is False
    assert failed.error_message == "remote lookup failed"


def test_repository_commit_watch_result_is_immutable():
    result = RepositoryCommitWatchResult(status=WATCH_STATUS_CURRENT)

    with pytest.raises(FrozenInstanceError):
        result.status = WATCH_STATUS_FAILED


def test_repository_commit_watcher_run_result_summarizes_results():
    result = RepositoryCommitWatcherRunResult(
        checked_count=1,
        results=[
            RepositoryCommitWatchResult(
                status=WATCH_STATUS_SYNC_QUEUED,
                sync_job_id="job-123",
            ),
            RepositoryCommitWatchResult(
                status=WATCH_STATUS_FAILED,
                error_message="remote lookup failed",
            ),
        ],
    )

    assert result.checked_count == 1
    assert result.queued_count == 1
    assert result.failed_count == 1
    assert result.to_dict()["queued_count"] == 1
    assert result.to_dict()["failed_count"] == 1


def test_repository_commit_watcher_run_result_uses_independent_result_lists():
    first = RepositoryCommitWatcherRunResult(checked_count=0)
    second = RepositoryCommitWatcherRunResult(checked_count=0)

    assert first.results == []
    assert second.results == []
    assert first.results is not second.results


def test_watch_terminal_statuses_include_public_result_states():
    assert WATCH_TERMINAL_STATUSES == {
        WATCH_STATUS_NO_REPOSITORY,
        WATCH_STATUS_CURRENT,
        WATCH_STATUS_SYNC_ALREADY_ACTIVE,
        WATCH_STATUS_SYNC_QUEUED,
        WATCH_STATUS_FAILED,
    }


def test_resolve_active_repository_connection_returns_none_without_repository(
    db_session,
):
    assert resolve_active_repository_connection(db_session) is None


def test_resolve_active_repository_connection_returns_configured_github_repository(
    db_session,
):
    repository = create_repository(db_session)

    resolved = resolve_active_repository_connection(db_session)

    assert resolved is not None
    assert resolved.id == repository.id
    assert resolved.provider == "github"
    assert resolved.connection_status == "configured"


def test_resolve_active_repository_connection_ignores_unconfigured_repository(
    db_session,
):
    repository = create_repository(db_session)
    repository.connection_status = "failed"
    db_session.add(repository)
    db_session.commit()

    assert resolve_active_repository_connection(db_session) is None


def test_resolve_active_repository_connection_ignores_non_github_repository(
    db_session,
):
    repository = create_repository(db_session)
    repository.provider = "gitlab"
    db_session.add(repository)
    db_session.commit()

    assert resolve_active_repository_connection(db_session) is None


def test_resolve_active_repository_connection_uses_latest_configured_repository(
    db_session,
):
    older = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Older Repo",
            owner="local",
            repo="older",
            default_branch="main",
        ),
    )
    newer = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Newer Repo",
            owner="local",
            repo="newer",
            default_branch="main",
        ),
    )

    resolved = resolve_active_repository_connection(db_session)

    assert resolved is not None
    assert resolved.id == newer.id
    assert resolved.id != older.id


def test_scan_repository_connection_resolves_remote_head(db_session):
    repository = create_repository(db_session)
    git_client = FakeRemoteHeadClient(remote_commit_sha="c" * 40)

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
        queue_sync=False,
    )

    assert result.status == WATCH_STATUS_SYNC_REQUIRED
    assert result.sync_needed is True
    assert result.repository_connection_id == repository.id
    assert result.repository_name == "Demo Repo"
    assert result.owner == "local"
    assert result.repo == "demo_order_service"
    assert result.branch == "main"
    assert result.remote_commit_sha == "c" * 40
    assert result.latest_snapshot_commit_sha is None
    assert result.sync_job_id is None
    assert result.error_message is None
    assert git_client.calls == [
        ("https://example.test/local/demo_order_service.git", "main")
    ]


def test_scan_repository_connection_reports_remote_lookup_failure(db_session):
    repository = create_repository(db_session)
    git_client = FakeRemoteHeadClient(error=RuntimeError("remote lookup failed"))

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
    )

    assert result.status == WATCH_STATUS_FAILED
    assert result.sync_needed is False
    assert result.repository_connection_id == repository.id
    assert result.remote_commit_sha is None
    assert result.error_message == "remote lookup failed"


def test_scan_repository_connection_reports_clone_url_failure(db_session):
    repository = create_repository(db_session)
    git_client = FakeRemoteHeadClient()

    def failing_clone_url_builder(repository):
        raise RuntimeError("clone URL failed")

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=failing_clone_url_builder,
    )

    assert result.status == WATCH_STATUS_FAILED
    assert result.error_message == "clone URL failed"
    assert git_client.calls == []


def test_scan_repository_connection_reports_current_when_snapshot_matches_remote(
    db_session,
    tmp_path,
    fake_queue,
):
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, repository.id, "c" * 40, tmp_path)
    git_client = FakeRemoteHeadClient(remote_commit_sha="c" * 40)

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
        queue_service=fake_queue,
    )

    assert result.status == WATCH_STATUS_CURRENT
    assert result.sync_needed is False
    assert result.latest_snapshot_commit_sha == "c" * 40
    assert result.remote_commit_sha == "c" * 40
    assert result.sync_job_id is None
    assert fake_queue.messages == []


def test_scan_repository_connection_queues_initial_sync_without_snapshot(
    db_session,
    fake_queue,
):
    repository = create_repository(db_session)
    git_client = FakeRemoteHeadClient(remote_commit_sha="c" * 40)

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
        queue_service=fake_queue,
    )

    db_session.refresh(repository)
    job = get_job(db_session, result.sync_job_id)
    assert result.status == WATCH_STATUS_SYNC_QUEUED
    assert result.sync_needed is True
    assert result.sync_queued is True
    assert result.latest_snapshot_commit_sha is None
    assert result.remote_commit_sha == "c" * 40
    assert job is not None
    assert job.status == JOB_STATUS_QUEUED
    assert job.job_type == JOB_TYPE_REPO_SYNC
    assert job.resource_type == RESOURCE_TYPE_REPOSITORY_CONNECTION
    assert job.resource_id == repository.id
    assert job.sqs_message_id == "test-message-id"
    assert repository.last_sync_job_id == job.id
    assert fake_queue.messages == [
        {
            "event_type": "repo.sync.requested",
            "job_id": job.id,
            "repository_connection_id": repository.id,
            "requested_at": fake_queue.messages[0]["requested_at"],
        }
    ]


def test_scan_repository_connection_queues_sync_when_remote_is_newer(
    db_session,
    tmp_path,
    fake_queue,
):
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, repository.id, "a" * 40, tmp_path)
    git_client = FakeRemoteHeadClient(remote_commit_sha="c" * 40)

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
        queue_service=fake_queue,
    )

    job = get_job(db_session, result.sync_job_id)
    assert job is not None
    payload = json.loads(job.payload_json)
    assert result.status == WATCH_STATUS_SYNC_QUEUED
    assert result.latest_snapshot_commit_sha == "a" * 40
    assert result.remote_commit_sha == "c" * 40
    assert payload == {
        "branch": "main",
        "detected_commit_sha": "c" * 40,
        "repository_connection_id": repository.id,
        "trigger": WATCH_TRIGGER_COMMIT_WATCHER,
    }


def test_scan_repository_connection_does_not_queue_when_queued_sync_exists(
    db_session,
    tmp_path,
    fake_queue,
):
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, repository.id, "a" * 40, tmp_path)
    active_job = create_active_sync_job(db_session, repository.id)
    git_client = FakeRemoteHeadClient(remote_commit_sha="c" * 40)

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
        queue_service=fake_queue,
    )

    assert result.status == WATCH_STATUS_SYNC_ALREADY_ACTIVE
    assert result.latest_snapshot_commit_sha == "a" * 40
    assert result.remote_commit_sha == "c" * 40
    assert result.active_sync_job_id == active_job.id
    assert result.sync_job_id is None
    assert fake_queue.messages == []


def test_scan_repository_connection_does_not_queue_when_running_sync_exists(
    db_session,
    fake_queue,
):
    repository = create_repository(db_session)
    active_job = create_active_sync_job(db_session, repository.id)
    mark_job_running(db_session, active_job)
    git_client = FakeRemoteHeadClient(remote_commit_sha="c" * 40)

    result = scan_repository_connection(
        db_session,
        repository,
        git_client=git_client,
        clone_url_builder=static_clone_url,
        queue_service=fake_queue,
    )

    assert result.status == WATCH_STATUS_SYNC_ALREADY_ACTIVE
    assert result.active_sync_job_id == active_job.id
    assert fake_queue.messages == []


def test_get_active_repository_sync_job_returns_latest_queued_or_running_job(
    db_session,
):
    repository = create_repository(db_session)
    active_job = create_active_sync_job(db_session, repository.id)

    assert get_active_repository_sync_job(db_session, repository.id).id == active_job.id


def test_queue_repository_sync_job_creates_existing_repo_sync_message(
    db_session,
    fake_queue,
):
    repository = create_repository(db_session)

    job = queue_repository_sync_job(
        db_session,
        repository,
        remote_commit_sha="c" * 40,
        queue_service=fake_queue,
    )

    db_session.refresh(repository)
    payload = json.loads(job.payload_json)
    assert job.status == JOB_STATUS_QUEUED
    assert job.job_type == JOB_TYPE_REPO_SYNC
    assert job.resource_type == RESOURCE_TYPE_REPOSITORY_CONNECTION
    assert job.resource_id == repository.id
    assert job.sqs_message_id == "test-message-id"
    assert payload["trigger"] == WATCH_TRIGGER_COMMIT_WATCHER
    assert payload["detected_commit_sha"] == "c" * 40
    assert payload["branch"] == "main"
    assert repository.last_sync_job_id == job.id
    assert fake_queue.messages[0]["event_type"] == "repo.sync.requested"
    assert fake_queue.messages[0]["job_id"] == job.id
    assert fake_queue.messages[0]["repository_connection_id"] == repository.id


def test_queue_repository_sync_job_marks_job_failed_when_queue_send_fails(
    db_session,
):
    repository = create_repository(db_session)

    with pytest.raises(RuntimeError, match="queue send failed"):
        queue_repository_sync_job(
            db_session,
            repository,
            remote_commit_sha="c" * 40,
            queue_service=FailingQueueService(),
        )

    active_job = get_active_repository_sync_job(db_session, repository.id)
    jobs = list(db_session.scalars(select(Job)).all())

    assert active_job is None
    assert repository.last_sync_job_id is None
    assert len(jobs) == 1
    assert jobs[0].status == JOB_STATUS_FAILED
    assert jobs[0].error_message == "queue send failed"
