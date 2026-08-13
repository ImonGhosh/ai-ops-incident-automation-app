from pathlib import Path

import pytest

from app.core.runtime_paths import RuntimePaths
from app.repositories.inspection import (
    RepositoryInspectionError,
    inspect_repository,
    list_files,
    read_file,
    search_text,
)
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
    (snapshot_path / "node_modules").mkdir()
    (snapshot_path / "__pycache__").mkdir()

    (snapshot_path / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (snapshot_path / "pyproject.toml").write_text(
        "[project]\nname = \"demo\"\n",
        encoding="utf-8",
    )
    (snapshot_path / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (snapshot_path / "Dockerfile").write_text("FROM python:3.12\n", encoding="utf-8")
    (snapshot_path / "app" / "main.py").write_text(
        "def handler():\n    return 'needle'\n",
        encoding="utf-8",
    )
    (snapshot_path / "app" / "settings.py").write_text(
        "VALUE = 'needle'\n",
        encoding="utf-8",
    )
    (snapshot_path / ".github" / "workflows" / "ci.yml").write_text(
        "name: ci\n",
        encoding="utf-8",
    )
    (snapshot_path / "node_modules" / "package.js").write_text(
        "needle\n",
        encoding="utf-8",
    )
    (snapshot_path / "__pycache__" / "main.pyc").write_bytes(b"compiled")
    (snapshot_path / ".env").write_text("SECRET=value\n", encoding="utf-8")
    (snapshot_path / "image.bin").write_bytes(b"abc\x00def")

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


def test_list_files_returns_snapshot_files_with_default_exclusions(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    files = list_files(db_session, runtime_paths, repository.id)
    paths = [entry.path for entry in files]

    assert "README.md" in paths
    assert "app/main.py" in paths
    assert "pyproject.toml" in paths
    assert ".github/workflows/ci.yml" in paths
    assert ".env" not in paths
    assert "node_modules/package.js" not in paths
    assert "__pycache__/main.pyc" not in paths


def test_list_files_can_start_from_subdirectory(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    files = list_files(db_session, runtime_paths, repository.id, path="app")
    paths = [entry.path for entry in files]

    assert paths == ["app/main.py", "app/settings.py"]


def test_read_file_returns_guarded_text_content(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    file_content = read_file(db_session, runtime_paths, repository.id, "app/main.py")

    assert file_content.path == "app/main.py"
    assert "def handler" in file_content.content
    assert file_content.size_bytes > 0


def test_read_file_rejects_excluded_or_binary_files(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    with pytest.raises(ValueError):
        read_file(db_session, runtime_paths, repository.id, ".env")

    with pytest.raises(ValueError):
        read_file(db_session, runtime_paths, repository.id, "image.bin")


def test_search_text_returns_structured_matches_and_respects_exclusions(
    db_session,
    tmp_path,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    matches = search_text(db_session, runtime_paths, repository.id, "needle")

    assert [(match.path, match.line_number, match.line) for match in matches] == [
        ("app/main.py", 2, "    return 'needle'"),
        ("app/settings.py", 1, "VALUE = 'needle'"),
    ]


def test_search_text_supports_include_and_exclude_globs(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    included = search_text(
        db_session,
        runtime_paths,
        repository.id,
        "needle",
        include_globs=["*.py"],
        exclude_globs=["*settings.py"],
    )

    assert [(match.path, match.line_number) for match in included] == [
        ("app/main.py", 2)
    ]


def test_search_text_truncates_at_result_limit(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    create_completed_snapshot(db_session, runtime_paths, repository.id)

    matches = search_text(
        db_session,
        runtime_paths,
        repository.id,
        "needle",
        max_results=1,
    )

    assert [(match.path, match.line_number) for match in matches] == [
        ("app/main.py", 2)
    ]


def test_inspect_repository_detects_common_files_and_workflows(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    snapshot = create_completed_snapshot(db_session, runtime_paths, repository.id)

    summary = inspect_repository(db_session, runtime_paths, repository.id)

    assert summary.repository_connection_id == repository.id
    assert summary.commit_sha == snapshot.commit_sha
    assert summary.branch == "main"
    assert "README.md" in summary.config_files
    assert "pyproject.toml" in summary.config_files
    assert "requirements.txt" in summary.config_files
    assert "Dockerfile" in summary.config_files
    assert summary.github_workflows == [".github/workflows/ci.yml"]
    assert "app/main.py" in summary.files


def test_inspection_can_target_specific_commit(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)
    first = create_completed_snapshot(
        db_session,
        runtime_paths,
        repository.id,
        commit_sha="a" * 40,
    )
    second = create_completed_snapshot(
        db_session,
        runtime_paths,
        repository.id,
        commit_sha="b" * 40,
    )

    summary = inspect_repository(
        db_session,
        runtime_paths,
        repository.id,
        commit_sha=first.commit_sha,
    )

    assert second.commit_sha == "b" * 40
    assert summary.commit_sha == first.commit_sha


def test_inspection_rejects_missing_or_outside_snapshot(db_session, tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    repository = create_repository(db_session)

    with pytest.raises(RepositoryInspectionError, match="not found"):
        list_files(db_session, runtime_paths, repository.id)

    outside = tmp_path / "outside"
    outside.mkdir()
    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
    )
    mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha="c" * 40,
        local_path=str(outside),
    )

    with pytest.raises(RepositoryInspectionError, match="outside runtime"):
        list_files(db_session, runtime_paths, repository.id)
