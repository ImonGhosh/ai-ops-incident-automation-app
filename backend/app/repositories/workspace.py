from dataclasses import dataclass
from pathlib import Path
import re

from app.core.runtime_paths import RuntimePaths

REPOSITORY_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
COMMIT_SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{7,64}$")


class RepositoryWorkspaceError(ValueError):
    """Raised when a repository workspace path would be invalid or unsafe."""


@dataclass(frozen=True)
class RepositoryWorkspacePaths:
    repository_id: str
    root: Path
    worktree: Path
    snapshots: Path
    current: Path

    def snapshot_path(self, commit_sha: str) -> Path:
        safe_commit_sha = validate_commit_sha(commit_sha)
        return resolve_child_path(self.snapshots, safe_commit_sha)

    @property
    def required_directories(self) -> tuple[Path, Path, Path]:
        return (self.root, self.worktree, self.snapshots)

    def ensure_directories(self) -> None:
        for directory in self.required_directories:
            directory.mkdir(parents=True, exist_ok=True)


def validate_repository_id(repository_id: str) -> str:
    if not repository_id:
        raise RepositoryWorkspaceError("Repository id must not be empty.")
    if repository_id in {".", ".."}:
        raise RepositoryWorkspaceError("Repository id must be a path segment.")
    if not REPOSITORY_ID_PATTERN.fullmatch(repository_id):
        raise RepositoryWorkspaceError("Repository id contains unsupported characters.")
    return repository_id


def validate_commit_sha(commit_sha: str) -> str:
    if not commit_sha:
        raise RepositoryWorkspaceError("Commit SHA must not be empty.")
    if not COMMIT_SHA_PATTERN.fullmatch(commit_sha):
        raise RepositoryWorkspaceError("Commit SHA must be 7 to 64 hexadecimal characters.")
    return commit_sha.lower()


def resolve_child_path(parent: Path, child_name: str) -> Path:
    child_path = (parent / child_name).resolve()
    parent_path = parent.resolve()
    if not child_path.is_relative_to(parent_path):
        raise RepositoryWorkspaceError("Resolved path escaped the repository workspace.")
    return child_path


def get_repository_workspace_paths(
    runtime_paths: RuntimePaths,
    repository_id: str,
) -> RepositoryWorkspacePaths:
    safe_repository_id = validate_repository_id(repository_id)
    repos_root = runtime_paths.repos.resolve()
    repository_root = resolve_child_path(repos_root, safe_repository_id)
    worktree = resolve_child_path(repository_root, "work")
    snapshots = resolve_child_path(repository_root, "snapshots")
    current = resolve_child_path(repository_root, "current")

    return RepositoryWorkspacePaths(
        repository_id=safe_repository_id,
        root=repository_root,
        worktree=worktree,
        snapshots=snapshots,
        current=current,
    )
