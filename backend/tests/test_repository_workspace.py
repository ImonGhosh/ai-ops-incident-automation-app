from pathlib import Path

import pytest

from app.core.runtime_paths import RuntimePaths
from app.repositories.workspace import (
    RepositoryWorkspaceError,
    get_repository_workspace_paths,
)


def test_repository_workspace_paths_are_rooted_under_runtime_repos(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    paths = get_repository_workspace_paths(runtime_paths, "repo-123")

    assert paths.repository_id == "repo-123"
    assert paths.root == (runtime_paths.repos / "repo-123").resolve()
    assert paths.worktree == (runtime_paths.repos / "repo-123" / "work").resolve()
    assert paths.snapshots == (
        runtime_paths.repos / "repo-123" / "snapshots"
    ).resolve()
    assert paths.current == (runtime_paths.repos / "repo-123" / "current").resolve()
    assert paths.root.is_relative_to(runtime_paths.repos)
    assert paths.worktree.is_relative_to(runtime_paths.repos)
    assert paths.snapshots.is_relative_to(runtime_paths.repos)
    assert paths.current.is_relative_to(runtime_paths.repos)


def test_repository_workspace_ensure_directories_creates_expected_directories(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    paths = get_repository_workspace_paths(runtime_paths, "repo-123")

    paths.ensure_directories()

    assert paths.root.is_dir()
    assert paths.worktree.is_dir()
    assert paths.snapshots.is_dir()
    assert not paths.current.exists()


def test_repository_snapshot_path_is_commit_addressed(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    paths = get_repository_workspace_paths(runtime_paths, "repo-123")

    snapshot_path = paths.snapshot_path("ABCDEF1234567890")

    assert snapshot_path == (
        runtime_paths.repos / "repo-123" / "snapshots" / "abcdef1234567890"
    ).resolve()
    assert snapshot_path.is_relative_to(paths.snapshots)


@pytest.mark.parametrize(
    "repository_id",
    [
        "",
        ".",
        "..",
        "../repo",
        "repo/child",
        "repo\\child",
        "C:/repo",
        "repo:id",
    ],
)
def test_repository_workspace_rejects_unsafe_repository_ids(
    tmp_path,
    repository_id: str,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")

    with pytest.raises(RepositoryWorkspaceError):
        get_repository_workspace_paths(runtime_paths, repository_id)


@pytest.mark.parametrize(
    "commit_sha",
    [
        "",
        "abc123",
        "not-a-sha",
        "../abcdef1",
        "abcdefg",
        "g" * 40,
        "a" * 65,
    ],
)
def test_repository_snapshot_path_rejects_invalid_commit_sha(
    tmp_path,
    commit_sha: str,
):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    paths = get_repository_workspace_paths(runtime_paths, "repo-123")

    with pytest.raises(RepositoryWorkspaceError):
        paths.snapshot_path(commit_sha)


def test_repository_workspace_does_not_create_directories_outside_repos(tmp_path):
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    paths = get_repository_workspace_paths(runtime_paths, "repo-123")

    paths.ensure_directories()

    created_paths = [path for path in runtime_paths.root.rglob("*") if path.is_dir()]
    assert sorted(path.relative_to(runtime_paths.root) for path in created_paths) == [
        Path("repos"),
        Path("repos/repo-123"),
        Path("repos/repo-123/snapshots"),
        Path("repos/repo-123/work"),
    ]
