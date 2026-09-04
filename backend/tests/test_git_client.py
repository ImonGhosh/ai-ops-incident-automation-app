from pathlib import Path
import subprocess

import pytest

from app.repositories.git_client import (
    GitClientError,
    LocalGitClient,
    build_github_clone_url,
    validate_git_branch_name,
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


def test_build_github_clone_url():
    assert (
        build_github_clone_url("openai", "codex")
        == "https://github.com/openai/codex.git"
    )


@pytest.mark.parametrize(
    ("owner", "repo"),
    [
        ("", "repo"),
        ("owner", ""),
        ("../owner", "repo"),
        ("owner/name", "repo"),
        ("owner", "repo/name"),
        ("owner:name", "repo"),
    ],
)
def test_build_github_clone_url_rejects_unsafe_parts(owner: str, repo: str):
    with pytest.raises(GitClientError):
        build_github_clone_url(owner, repo)


def test_git_client_clones_fetches_checkouts_and_resolves_commit(tmp_path):
    source, remote, initial_commit_sha = create_source_repository(tmp_path)
    worktree = tmp_path / "runtime" / "repos" / "repo-123" / "work"
    client = LocalGitClient()

    cloned_commit_sha = client.sync_worktree(str(remote), worktree, "main")

    assert cloned_commit_sha == initial_commit_sha
    assert (worktree / ".git").exists()
    assert (worktree / "README.md").read_text(encoding="utf-8") == "# Demo Repo\n"
    assert client.current_commit_sha(worktree) == initial_commit_sha

    updated_commit_sha = commit_and_push_update(source, remote)
    fetched_commit_sha = client.sync_worktree(str(remote), worktree, "main")

    assert fetched_commit_sha == updated_commit_sha
    assert client.current_commit_sha(worktree) == updated_commit_sha
    assert (worktree / "requirements.txt").read_text(encoding="utf-8") == "fastapi\n"


def test_git_client_resolves_remote_branch_head(tmp_path):
    _, remote, expected_commit_sha = create_source_repository(tmp_path)
    client = LocalGitClient()

    commit_sha = client.remote_branch_head_sha(str(remote), "main")

    assert commit_sha == expected_commit_sha


def test_git_client_remote_branch_head_raises_for_missing_branch(tmp_path):
    _, remote, _ = create_source_repository(tmp_path)
    client = LocalGitClient()

    with pytest.raises(GitClientError, match="Remote branch was not found"):
        client.remote_branch_head_sha(str(remote), "missing-branch")


def test_git_client_exports_snapshot_without_git_directory(tmp_path):
    _, remote, commit_sha = create_source_repository(tmp_path)
    worktree = tmp_path / "runtime" / "repos" / "repo-123" / "work"
    snapshot = tmp_path / "runtime" / "repos" / "repo-123" / "snapshots" / commit_sha
    client = LocalGitClient()

    client.sync_worktree(str(remote), worktree, "main")
    client.export_snapshot(worktree, snapshot)

    assert (snapshot / "README.md").read_text(encoding="utf-8") == "# Demo Repo\n"
    assert (snapshot / "app" / "main.py").read_text(encoding="utf-8") == (
        "print('hello')\n"
    )
    assert not (snapshot / ".git").exists()
    assert not any(path.name == ".git" for path in snapshot.rglob("*"))


def test_git_client_export_rejects_non_empty_snapshot_path(tmp_path):
    _, remote, commit_sha = create_source_repository(tmp_path)
    worktree = tmp_path / "runtime" / "repos" / "repo-123" / "work"
    snapshot = tmp_path / "runtime" / "repos" / "repo-123" / "snapshots" / commit_sha
    snapshot.mkdir(parents=True)
    (snapshot / "existing.txt").write_text("existing\n", encoding="utf-8")
    client = LocalGitClient()

    client.sync_worktree(str(remote), worktree, "main")

    with pytest.raises(GitClientError):
        client.export_snapshot(worktree, snapshot)


def test_git_client_missing_branch_raises_clear_error(tmp_path):
    _, remote, _ = create_source_repository(tmp_path)
    worktree = tmp_path / "runtime" / "repos" / "repo-123" / "work"
    client = LocalGitClient()

    with pytest.raises(GitClientError, match="Git command failed"):
        client.sync_worktree(str(remote), worktree, "missing-branch")


@pytest.mark.parametrize(
    "branch",
    [
        "",
        " feature/main",
        "feature/main ",
        "-main",
        "refs/heads/main",
        "/main",
        "main/",
        "feature//main",
        "feature..main",
        "feature@{main",
        "@",
        "feature main",
        "feature:main",
        "feature\\main",
        ".hidden",
        "feature/.hidden",
        "feature/-main",
        "feature/main.lock",
        "main.",
    ],
)
def test_validate_git_branch_name_rejects_unsafe_branch_names(branch: str):
    with pytest.raises(GitClientError):
        validate_git_branch_name(branch)


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "feature/test",
        "release/2026.09",
        "bugfix_issue-123",
    ],
)
def test_validate_git_branch_name_allows_expected_branch_names(branch: str):
    assert validate_git_branch_name(branch) == branch


def test_git_client_validates_branch_before_running_remote_lookup(tmp_path):
    client = LocalGitClient(git_executable="missing-git-executable")

    with pytest.raises(GitClientError, match="unsupported characters"):
        client.remote_branch_head_sha(str(tmp_path / "missing.git"), "bad branch")
