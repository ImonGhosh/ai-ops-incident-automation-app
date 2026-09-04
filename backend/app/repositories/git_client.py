from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess

GITHUB_REPOSITORY_PART_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")
GIT_BRANCH_NAME_PATTERN = re.compile(r"^[A-Za-z0-9._/-]+$")
GIT_COMMIT_SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")


class GitClientError(RuntimeError):
    """Raised when a Git command or repository export fails."""


@dataclass(frozen=True)
class GitCommandResult:
    stdout: str
    stderr: str


def build_github_clone_url(owner: str, repo: str) -> str:
    safe_owner = validate_github_repository_part(owner, "owner")
    safe_repo = validate_github_repository_part(repo, "repo")
    return f"https://github.com/{safe_owner}/{safe_repo}.git"


def validate_github_repository_part(value: str, field_name: str) -> str:
    if not value:
        raise GitClientError(f"GitHub {field_name} must not be empty.")
    if value in {".", ".."}:
        raise GitClientError(f"GitHub {field_name} must be a path segment.")
    if not GITHUB_REPOSITORY_PART_PATTERN.fullmatch(value):
        raise GitClientError(f"GitHub {field_name} contains unsupported characters.")
    return value


def validate_git_branch_name(branch: str) -> str:
    if not branch:
        raise GitClientError("Git branch must not be empty.")
    if branch != branch.strip():
        raise GitClientError("Git branch must not contain surrounding whitespace.")
    if branch.startswith("-"):
        raise GitClientError("Git branch must not start with '-'.")
    if branch.startswith("refs/"):
        raise GitClientError("Git branch must be a branch name, not a full ref.")
    if branch.startswith("/") or branch.endswith("/"):
        raise GitClientError("Git branch must not start or end with '/'.")
    if branch.endswith("."):
        raise GitClientError("Git branch must not end with '.'.")
    if ".." in branch or "//" in branch or "@{" in branch:
        raise GitClientError("Git branch contains unsupported sequences.")
    if branch == "@":
        raise GitClientError("Git branch must not be '@'.")
    if not GIT_BRANCH_NAME_PATTERN.fullmatch(branch):
        raise GitClientError("Git branch contains unsupported characters.")

    for part in branch.split("/"):
        if part in {"", ".", ".."}:
            raise GitClientError("Git branch contains an invalid path component.")
        if part.startswith("."):
            raise GitClientError("Git branch components must not start with '.'.")
        if part.startswith("-"):
            raise GitClientError("Git branch components must not start with '-'.")
        if part.endswith(".lock"):
            raise GitClientError("Git branch components must not end with '.lock'.")

    return branch


class LocalGitClient:
    def __init__(
        self,
        git_executable: str = "git",
        timeout_seconds: int = 60,
    ) -> None:
        self.git_executable = git_executable
        self.timeout_seconds = timeout_seconds

    def clone(self, clone_url: str, worktree_path: Path, branch: str) -> None:
        safe_branch = validate_git_branch_name(branch)
        worktree_parent = worktree_path.parent
        worktree_parent.mkdir(parents=True, exist_ok=True)
        self._run(
            [
                "clone",
                "--branch",
                safe_branch,
                "--single-branch",
                clone_url,
                str(worktree_path),
            ]
        )

    def fetch(self, worktree_path: Path) -> None:
        self._run(["-C", str(worktree_path), "fetch", "--prune", "origin"])

    def checkout_branch(self, worktree_path: Path, branch: str) -> None:
        safe_branch = validate_git_branch_name(branch)
        self._run(
            [
                "-C",
                str(worktree_path),
                "checkout",
                "-B",
                safe_branch,
                f"origin/{safe_branch}",
            ]
        )

    def current_commit_sha(self, worktree_path: Path) -> str:
        result = self._run(["-C", str(worktree_path), "rev-parse", "HEAD"])
        return result.stdout.strip().lower()

    def remote_branch_head_sha(self, clone_url: str, branch: str) -> str:
        safe_branch = validate_git_branch_name(branch)
        remote_ref = f"refs/heads/{safe_branch}"
        result = self._run(["ls-remote", "--heads", clone_url, remote_ref])
        output = result.stdout.strip()
        if not output:
            raise GitClientError(f"Remote branch was not found: {safe_branch}")

        first_line = output.splitlines()[0]
        commit_sha = first_line.split(maxsplit=1)[0].strip()
        if not GIT_COMMIT_SHA_PATTERN.fullmatch(commit_sha):
            raise GitClientError(
                f"Remote branch returned an invalid commit SHA: {safe_branch}"
            )
        return commit_sha.lower()

    def sync_worktree(self, clone_url: str, worktree_path: Path, branch: str) -> str:
        safe_branch = validate_git_branch_name(branch)
        if self._is_git_worktree(worktree_path):
            self.fetch(worktree_path)
            self.checkout_branch(worktree_path, safe_branch)
        else:
            self.clone(clone_url, worktree_path, safe_branch)
        return self.current_commit_sha(worktree_path)

    def export_snapshot(self, worktree_path: Path, snapshot_path: Path) -> None:
        if not self._is_git_worktree(worktree_path):
            raise GitClientError(f"Worktree is not a Git repository: {worktree_path}")
        if snapshot_path.exists() and any(snapshot_path.iterdir()):
            raise GitClientError(f"Snapshot path is not empty: {snapshot_path}")

        snapshot_path.mkdir(parents=True, exist_ok=True)

        for source_path in worktree_path.iterdir():
            if source_path.name == ".git":
                continue

            destination_path = snapshot_path / source_path.name
            if source_path.is_dir():
                shutil.copytree(
                    source_path,
                    destination_path,
                    ignore=shutil.ignore_patterns(".git"),
                    dirs_exist_ok=True,
                )
            else:
                shutil.copy2(source_path, destination_path)

    def _is_git_worktree(self, worktree_path: Path) -> bool:
        return (worktree_path / ".git").exists()

    def _run(self, args: list[str]) -> GitCommandResult:
        command = [self.git_executable, *args]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                check=False,
                text=True,
                timeout=self.timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise GitClientError(
                f"Git executable was not found: {self.git_executable}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise GitClientError(f"Git command timed out: {' '.join(command)}") from exc

        if completed.returncode != 0:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise GitClientError(f"Git command failed: {' '.join(command)}: {detail}")

        return GitCommandResult(
            stdout=completed.stdout,
            stderr=completed.stderr,
        )
