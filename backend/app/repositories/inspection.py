from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.runtime_paths import RuntimePaths
from app.db.models import RepositorySnapshot
from app.repositories.guardrails import (
    DEFAULT_MAX_FILE_SIZE_BYTES,
    DEFAULT_MAX_SEARCH_RESULTS,
    RepositoryAccessError,
    ensure_file_size_within_limit,
    ensure_text_file,
    is_excluded_repository_path,
    read_text_file_with_guardrails,
    resolve_snapshot_path,
)
from app.services.repository_snapshot_service import (
    SNAPSHOT_STATUS_COMPLETED,
    get_latest_successful_repository_snapshot,
    get_repository_snapshot_by_commit,
)

DEFAULT_LIST_FILE_LIMIT = 1000
COMMON_REPOSITORY_FILES = (
    "README.md",
    "README.rst",
    "README.txt",
    "pyproject.toml",
    "requirements.txt",
    "package.json",
    "Dockerfile",
    "docker-compose.yml",
)


class RepositoryInspectionError(ValueError):
    """Raised when repository inspection cannot be completed."""


@dataclass(frozen=True)
class RepositoryFileEntry:
    path: str
    size_bytes: int


@dataclass(frozen=True)
class RepositoryFileContent:
    path: str
    content: str
    size_bytes: int


@dataclass(frozen=True)
class RepositorySearchMatch:
    path: str
    line_number: int
    line: str


@dataclass(frozen=True)
class RepositoryInspectionSummary:
    repository_connection_id: str
    commit_sha: str
    branch: str | None
    local_path: str
    files: list[str]
    config_files: list[str]
    github_workflows: list[str]


def resolve_repository_snapshot(
    db: Session,
    runtime_paths: RuntimePaths,
    repository_connection_id: str,
    commit_sha: str | None = None,
) -> RepositorySnapshot:
    snapshot = (
        get_repository_snapshot_by_commit(db, repository_connection_id, commit_sha)
        if commit_sha is not None
        else get_latest_successful_repository_snapshot(db, repository_connection_id)
    )
    if snapshot is None:
        raise RepositoryInspectionError("Repository snapshot was not found.")
    if snapshot.status != SNAPSHOT_STATUS_COMPLETED:
        raise RepositoryInspectionError("Repository snapshot is not completed.")
    if snapshot.commit_sha is None:
        raise RepositoryInspectionError("Repository snapshot has no commit SHA.")
    if snapshot.local_path is None:
        raise RepositoryInspectionError("Repository snapshot has no local path.")

    snapshot_path = Path(snapshot.local_path).resolve()
    repos_root = runtime_paths.repos.resolve()
    if not snapshot_path.is_relative_to(repos_root):
        raise RepositoryInspectionError("Repository snapshot path is outside runtime.")
    if not snapshot_path.is_dir():
        raise RepositoryInspectionError("Repository snapshot path does not exist.")

    return snapshot


def snapshot_root(snapshot: RepositorySnapshot) -> Path:
    if snapshot.local_path is None:
        raise RepositoryInspectionError("Repository snapshot has no local path.")
    return Path(snapshot.local_path).resolve()


def repository_relative_path(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def list_files(
    db: Session,
    runtime_paths: RuntimePaths,
    repository_connection_id: str,
    commit_sha: str | None = None,
    path: str | Path | None = None,
    limit: int = DEFAULT_LIST_FILE_LIMIT,
) -> list[RepositoryFileEntry]:
    if limit < 1:
        raise RepositoryInspectionError("File list limit must be positive.")

    snapshot = resolve_repository_snapshot(
        db,
        runtime_paths,
        repository_connection_id,
        commit_sha=commit_sha,
    )
    root = snapshot_root(snapshot)
    start = root if path is None else resolve_snapshot_path(root, path)
    if not start.exists():
        raise RepositoryInspectionError("Repository path does not exist.")

    candidate_files = [start] if start.is_file() else start.rglob("*")
    entries: list[RepositoryFileEntry] = []

    for candidate in candidate_files:
        if len(entries) >= limit:
            break
        if not candidate.is_file():
            continue
        relative_path = repository_relative_path(root, candidate)
        if is_excluded_repository_path(relative_path):
            continue
        entries.append(
            RepositoryFileEntry(
                path=relative_path,
                size_bytes=candidate.stat().st_size,
            )
        )

    return sorted(entries, key=lambda entry: entry.path)


def read_file(
    db: Session,
    runtime_paths: RuntimePaths,
    repository_connection_id: str,
    file_path: str | Path,
    commit_sha: str | None = None,
    max_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
) -> RepositoryFileContent:
    snapshot = resolve_repository_snapshot(
        db,
        runtime_paths,
        repository_connection_id,
        commit_sha=commit_sha,
    )
    root = snapshot_root(snapshot)
    resolved = resolve_snapshot_path(root, file_path)
    content = read_text_file_with_guardrails(
        root,
        file_path,
        max_bytes=max_bytes,
    )
    return RepositoryFileContent(
        path=repository_relative_path(root, resolved),
        content=content,
        size_bytes=resolved.stat().st_size,
    )


def search_text(
    db: Session,
    runtime_paths: RuntimePaths,
    repository_connection_id: str,
    query: str,
    commit_sha: str | None = None,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
    max_results: int = DEFAULT_MAX_SEARCH_RESULTS,
    max_file_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
) -> list[RepositorySearchMatch]:
    if not query:
        raise RepositoryInspectionError("Search query must not be empty.")
    if max_results < 1:
        raise RepositoryInspectionError("Maximum search results must be positive.")

    snapshot = resolve_repository_snapshot(
        db,
        runtime_paths,
        repository_connection_id,
        commit_sha=commit_sha,
    )
    root = snapshot_root(snapshot)
    matches: list[RepositorySearchMatch] = []

    for candidate in sorted(root.rglob("*")):
        if not candidate.is_file():
            continue
        relative_path = repository_relative_path(root, candidate)
        if is_excluded_repository_path(relative_path):
            continue
        if include_globs and not any(
            candidate.match(pattern) for pattern in include_globs
        ):
            continue
        if exclude_globs and any(candidate.match(pattern) for pattern in exclude_globs):
            continue

        try:
            ensure_text_file(candidate)
            ensure_file_size_within_limit(candidate, max_bytes=max_file_bytes)
            content = candidate.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError, RepositoryAccessError):
            continue

        for line_number, line in enumerate(content.splitlines(), start=1):
            if query in line:
                if len(matches) >= max_results:
                    return matches
                matches.append(
                    RepositorySearchMatch(
                        path=relative_path,
                        line_number=line_number,
                        line=line,
                    )
                )

    return matches


def inspect_repository(
    db: Session,
    runtime_paths: RuntimePaths,
    repository_connection_id: str,
    commit_sha: str | None = None,
) -> RepositoryInspectionSummary:
    snapshot = resolve_repository_snapshot(
        db,
        runtime_paths,
        repository_connection_id,
        commit_sha=commit_sha,
    )
    root = snapshot_root(snapshot)

    config_files = [
        file_path
        for file_path in COMMON_REPOSITORY_FILES
        if (root / file_path).is_file()
    ]
    github_workflows = [
        repository_relative_path(root, workflow)
        for workflow in sorted((root / ".github" / "workflows").glob("*"))
        if workflow.is_file() and not is_excluded_repository_path(
            repository_relative_path(root, workflow)
        )
    ] if (root / ".github" / "workflows").is_dir() else []

    return RepositoryInspectionSummary(
        repository_connection_id=repository_connection_id,
        commit_sha=snapshot.commit_sha or "",
        branch=snapshot.branch,
        local_path=str(root),
        files=[entry.path for entry in list_files(
            db,
            runtime_paths,
            repository_connection_id,
            commit_sha=snapshot.commit_sha,
        )],
        config_files=config_files,
        github_workflows=github_workflows,
    )
