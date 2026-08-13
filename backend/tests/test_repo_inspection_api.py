from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.routes.repo_inspection import (
    inspect_repository_endpoint,
    list_repository_files_endpoint,
    read_repository_file_endpoint,
    search_repository_text_endpoint,
)
from app.core.runtime_paths import RuntimePaths
from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.repository_snapshot_service import (
    create_repository_snapshot,
    mark_repository_snapshot_completed,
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


def create_completed_snapshot(
    db_session,
    runtime_paths: RuntimePaths,
    repository_id: str,
    commit_sha: str = "a" * 40,
):
    snapshot_path = runtime_paths.repos / repository_id / "snapshots" / commit_sha
    (snapshot_path / "app").mkdir(parents=True)
    (snapshot_path / ".github" / "workflows").mkdir(parents=True)

    (snapshot_path / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (snapshot_path / "pyproject.toml").write_text(
        "[project]\nname = \"demo\"\n",
        encoding="utf-8",
    )
    (snapshot_path / "app" / "main.py").write_text(
        "def handler():\n    return 'needle'\n",
        encoding="utf-8",
    )
    (snapshot_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\n",
        encoding="utf-8",
    )
    (snapshot_path / ".env").write_text("SECRET=value\n", encoding="utf-8")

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
        local_path=str(snapshot_path.resolve()),
    )


def test_list_repository_files_endpoint_returns_current_snapshot_files(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    response = list_repository_files_endpoint(
        repository.id,
        "current",
        db=db_session,
        runtime_paths=runtime_paths,
    )
    paths = [entry.path for entry in response]

    assert "README.md" in paths
    assert "app/main.py" in paths
    assert ".env" not in paths


def test_list_repository_files_endpoint_supports_subdirectory_query(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    response = list_repository_files_endpoint(
        repository.id,
        "current",
        path="app",
        db=db_session,
        runtime_paths=runtime_paths,
    )

    assert [entry.path for entry in response] == ["app/main.py"]


def test_read_repository_file_endpoint_returns_file_content(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    response = read_repository_file_endpoint(
        repository.id,
        "current",
        "README.md",
        db=db_session,
        runtime_paths=runtime_paths,
    )

    assert response.path == "README.md"
    assert response.content == "# Demo Repo\n"


def test_search_repository_text_endpoint_returns_matches(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    response = search_repository_text_endpoint(
        repository.id,
        "current",
        q="needle",
        db=db_session,
        runtime_paths=runtime_paths,
    )

    assert [(match.path, match.line_number) for match in response] == [
        ("app/main.py", 2)
    ]


def test_inspect_repository_endpoint_returns_summary_for_explicit_commit(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    snapshot = create_completed_snapshot(db_session, runtime_paths, repository.id)

    response = inspect_repository_endpoint(
        repository.id,
        snapshot.commit_sha,
        db=db_session,
        runtime_paths=runtime_paths,
    )

    assert response.repository_connection_id == repository.id
    assert response.commit_sha == snapshot.commit_sha
    assert "README.md" in response.config_files
    assert "pyproject.toml" in response.config_files
    assert response.github_workflows == [".github/workflows/ci.yml"]


def test_repo_inspection_endpoints_return_404_for_missing_repo(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(HTTPException) as error:
        list_repository_files_endpoint(
            "missing-repo",
            "current",
            db=db_session,
            runtime_paths=runtime_paths,
        )

    assert error.value.status_code == 404
    assert error.value.detail["code"] == "resource_not_found"


def test_repo_inspection_endpoints_return_404_for_missing_snapshot(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)

    with pytest.raises(HTTPException) as error:
        inspect_repository_endpoint(
            repository.id,
            "current",
            db=db_session,
            runtime_paths=runtime_paths,
        )

    assert error.value.status_code == 404
    assert error.value.detail["code"] == "resource_not_found"


def test_repo_inspection_endpoints_return_400_for_unsafe_paths(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    with pytest.raises(HTTPException) as error:
        read_repository_file_endpoint(
            repository.id,
            "current",
            "../secret.txt",
            db=db_session,
            runtime_paths=runtime_paths,
        )

    assert error.value.status_code == 400
    assert error.value.detail["code"] == "invalid_repository_inspection_request"
