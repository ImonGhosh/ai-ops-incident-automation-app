import json

import pytest

from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.repository_commit_watcher_service import (
    RepositoryCommitWatcherRunResult,
    RepositoryCommitWatchResult,
    WATCH_STATUS_NO_REPOSITORY,
    WATCH_STATUS_SYNC_QUEUED,
)
from app.workers import repository_commit_watcher
from app.workers.repository_commit_watcher import (
    RepositoryCommitWatcherError,
    print_worker_result,
    run_repository_commit_watch_once,
)


class FakeRemoteHeadClient:
    def __init__(self, remote_commit_sha: str = "c" * 40) -> None:
        self.remote_commit_sha = remote_commit_sha

    def remote_branch_head_sha(self, clone_url: str, branch: str) -> str:
        return self.remote_commit_sha


def static_clone_url(repository):
    return f"https://example.test/{repository.owner}/{repository.repo}.git"


def create_repository(db_session):
    return create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
            default_branch="main",
        ),
    )


def test_run_repository_commit_watch_once_reports_no_repository(db_session):
    result = run_repository_commit_watch_once(db=db_session)

    assert result.checked_count == 0
    assert result.queued_count == 0
    assert result.failed_count == 0
    assert len(result.results) == 1
    assert result.results[0].status == WATCH_STATUS_NO_REPOSITORY
    assert result.results[0].error_message == (
        "No configured GitHub repository connection was found."
    )


def test_run_repository_commit_watch_once_scans_active_repository(
    db_session,
    fake_queue,
):
    repository = create_repository(db_session)

    result = run_repository_commit_watch_once(
        db=db_session,
        git_client=FakeRemoteHeadClient(),
        queue_service=fake_queue,
        clone_url_builder=static_clone_url,
    )

    assert result.checked_count == 1
    assert result.queued_count == 1
    assert result.results[0].status == WATCH_STATUS_SYNC_QUEUED
    assert result.results[0].repository_connection_id == repository.id
    assert fake_queue.messages[0]["event_type"] == "repo.sync.requested"


def test_run_repository_commit_watch_once_scans_repository_id_override(
    db_session,
    fake_queue,
):
    repository = create_repository(db_session)

    result = run_repository_commit_watch_once(
        db=db_session,
        repository_id=repository.id,
        git_client=FakeRemoteHeadClient(),
        queue_service=fake_queue,
        clone_url_builder=static_clone_url,
    )

    assert result.checked_count == 1
    assert result.results[0].repository_connection_id == repository.id


def test_run_repository_commit_watch_once_rejects_missing_repository_id(
    db_session,
):
    with pytest.raises(RepositoryCommitWatcherError, match="not found"):
        run_repository_commit_watch_once(
            db=db_session,
            repository_id="missing-repo",
        )


def test_print_worker_result_outputs_compact_json(db_session, fake_queue, capsys):
    create_repository(db_session)
    result = run_repository_commit_watch_once(
        db=db_session,
        git_client=FakeRemoteHeadClient(),
        queue_service=fake_queue,
        clone_url_builder=static_clone_url,
    )

    print_worker_result(result)

    payload = json.loads(capsys.readouterr().out)
    assert payload["checked_count"] == 1
    assert payload["queued_count"] == 1
    assert payload["failed_count"] == 0
    assert payload["results"][0]["status"] == WATCH_STATUS_SYNC_QUEUED
    assert payload["results"][0]["remote_commit_sha"] == "c" * 40


def test_main_rejects_invalid_interval():
    assert repository_commit_watcher.main(["--interval-seconds", "0"]) == 1


def test_main_rejects_invalid_max_iterations():
    assert repository_commit_watcher.main(["--max-iterations", "0"]) == 1


def test_main_handles_keyboard_interrupt(monkeypatch, capsys):
    class FakeSession:
        def close(self):
            pass

    monkeypatch.setattr(repository_commit_watcher, "init_db", lambda: None)
    monkeypatch.setattr(repository_commit_watcher, "SessionLocal", lambda: FakeSession())
    monkeypatch.setattr(
        repository_commit_watcher,
        "get_queue_service",
        lambda: object(),
    )
    monkeypatch.setattr(
        repository_commit_watcher,
        "run_repository_commit_watch_once",
        lambda **kwargs: RepositoryCommitWatcherRunResult(
            checked_count=0,
            results=[
                RepositoryCommitWatchResult(status=WATCH_STATUS_NO_REPOSITORY)
            ],
        ),
    )

    def raise_keyboard_interrupt(seconds):
        raise KeyboardInterrupt

    exit_code = repository_commit_watcher.main(
        ["--interval-seconds", "1"],
        sleep=raise_keyboard_interrupt,
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Repository commit watcher stopped." in captured.err
