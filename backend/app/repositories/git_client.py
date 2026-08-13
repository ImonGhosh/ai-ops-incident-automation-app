from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess

GITHUB_REPOSITORY_PART_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+$")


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


class LocalGitClient:
    def __init__(
        self,
        git_executable: str = "git",
        timeout_seconds: int = 60,
    ) -> None:
        self.git_executable = git_executable
        self.timeout_seconds = timeout_seconds

    def clone(self, clone_url: str, worktree_path: Path, branch: str) -> None:
        worktree_parent = worktree_path.parent
        worktree_parent.mkdir(parents=True, exist_ok=True)
        self._run(
            [
                "clone",
                "--branch",
                branch,
                "--single-branch",
                clone_url,
                str(worktree_path),
            ]
        )

    def fetch(self, worktree_path: Path) -> None:
        self._run(["-C", str(worktree_path), "fetch", "--prune", "origin"])

    def checkout_branch(self, worktree_path: Path, branch: str) -> None:
        self._run(
            [
                "-C",
                str(worktree_path),
                "checkout",
                "-B",
                branch,
                f"origin/{branch}",
            ]
        )

    def current_commit_sha(self, worktree_path: Path) -> str:
        result = self._run(["-C", str(worktree_path), "rev-parse", "HEAD"])
        return result.stdout.strip().lower()

    def sync_worktree(self, clone_url: str, worktree_path: Path, branch: str) -> str:
        if self._is_git_worktree(worktree_path):
            self.fetch(worktree_path)
            self.checkout_branch(worktree_path, branch)
        else:
            self.clone(clone_url, worktree_path, branch)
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
