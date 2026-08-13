import pytest
from fastapi import HTTPException

from app.api.routes.repos import get_repo_sync_job, request_repo_sync
from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.job_service import JOB_TYPE_REPO_SYNC


def test_repo_sync_endpoint_creates_queued_job(db_session, fake_queue):
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )

    response = request_repo_sync(
        repository.id,
        db=db_session,
        queue_service=fake_queue,
    )
    job = get_repo_sync_job(repository.id, response.job_id, db=db_session)

    assert response.status == "queued"
    assert response.repository_connection_id == repository.id
    assert response.sqs_message_id == fake_queue.message_id
    assert job.job_type == JOB_TYPE_REPO_SYNC
    assert job.status == "queued"
    assert job.sqs_message_id == fake_queue.message_id
    assert fake_queue.messages[0]["event_type"] == "repo.sync.requested"
    assert fake_queue.messages[0]["job_id"] == response.job_id
    assert fake_queue.messages[0]["repository_connection_id"] == repository.id


def test_repo_sync_missing_repo_returns_404(db_session, fake_queue):
    with pytest.raises(HTTPException) as error:
        request_repo_sync("missing-repo", db=db_session, queue_service=fake_queue)

    assert error.value.status_code == 404
    assert error.value.detail["code"] == "resource_not_found"

