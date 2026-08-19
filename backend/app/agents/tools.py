from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from pydantic_ai import RunContext
from sqlalchemy.orm import Session

from app.core.runtime_paths import RuntimePaths
from app.repositories import inspection as repository_inspection
from app.repositories.guardrails import DEFAULT_MAX_FILE_SIZE_BYTES


class RepositoryToolError(ValueError):
    """Raised when a guarded repository tool cannot be used safely."""


@dataclass
class RepositoryToolContext:
    db: Session | None
    runtime_paths: RuntimePaths | None
    repository_connection_id: str | None
    commit_sha: str | None
    max_tool_calls: int
    max_search_results: int
    max_file_read_bytes: int
    tool_call_count: int = 0
    tool_calls: list[str] = field(default_factory=list)

    @classmethod
    def from_analysis_context(
        cls,
        *,
        db: Session | None,
        runtime_paths: RuntimePaths | None,
        repository_connection_id: str | None,
        commit_sha: str | None,
        max_tool_calls: int,
        max_search_results: int,
        max_file_read_bytes: int,
    ) -> "RepositoryToolContext":
        return cls(
            db=db,
            runtime_paths=runtime_paths,
            repository_connection_id=repository_connection_id,
            commit_sha=commit_sha,
            max_tool_calls=max_tool_calls,
            max_search_results=max_search_results,
            max_file_read_bytes=max_file_read_bytes,
        )

    def record_tool_call(self, tool_name: str) -> None:
        if self.max_tool_calls < 1:
            raise RepositoryToolError("Repository tool call limit must be positive.")
        if self.tool_call_count >= self.max_tool_calls:
            raise RepositoryToolError(
                f"Repository tool call limit exceeded before {tool_name}."
            )
        self.tool_call_count += 1
        if tool_name not in self.tool_calls:
            self.tool_calls.append(tool_name)

    def unique_tool_calls(self) -> list[str]:
        return list(self.tool_calls)

    def require_repository(self) -> tuple[Session, RuntimePaths, str]:
        if self.db is None or self.runtime_paths is None or not self.repository_connection_id:
            raise RepositoryToolError("Repository context is not available for this incident.")
        return self.db, self.runtime_paths, self.repository_connection_id


def list_repository_files(
    ctx: RunContext["RepositoryToolContext"],
    path: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """List repository files using the guarded snapshot inspection API."""

    tool_context = get_tool_context(ctx)
    tool_context.record_tool_call("list_repository_files")
    db, runtime_paths, repository_connection_id = tool_context.require_repository()
    resolved_limit = bounded_positive_int(limit, default=100, maximum=1000)

    entries = repository_inspection.list_files(
        db,
        runtime_paths,
        repository_connection_id,
        commit_sha=tool_context.commit_sha,
        path=path,
        limit=resolved_limit,
    )
    return {
        "files": [
            {
                "path": entry.path,
                "size_bytes": entry.size_bytes,
            }
            for entry in entries
        ],
        "count": len(entries),
    }


def read_repository_file(
    ctx: RunContext["RepositoryToolContext"],
    file_path: str,
) -> dict[str, Any]:
    """Read one repository file through guarded snapshot access."""

    tool_context = get_tool_context(ctx)
    tool_context.record_tool_call("read_repository_file")
    db, runtime_paths, repository_connection_id = tool_context.require_repository()

    content = repository_inspection.read_file(
        db,
        runtime_paths,
        repository_connection_id,
        file_path=file_path,
        commit_sha=tool_context.commit_sha,
        max_bytes=tool_context.max_file_read_bytes or DEFAULT_MAX_FILE_SIZE_BYTES,
    )
    return {
        "path": content.path,
        "content": content.content,
        "size_bytes": content.size_bytes,
    }


def search_repository_text(
    ctx: RunContext["RepositoryToolContext"],
    query: str,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
) -> dict[str, Any]:
    """Search repository text through guarded snapshot access."""

    tool_context = get_tool_context(ctx)
    tool_context.record_tool_call("search_repository_text")
    db, runtime_paths, repository_connection_id = tool_context.require_repository()

    matches = repository_inspection.search_text(
        db,
        runtime_paths,
        repository_connection_id,
        query=query,
        commit_sha=tool_context.commit_sha,
        include_globs=include_globs,
        exclude_globs=exclude_globs,
        max_results=tool_context.max_search_results,
        max_file_bytes=tool_context.max_file_read_bytes,
    )
    return {
        "matches": [
            {
                "path": match.path,
                "line_number": match.line_number,
                "line": match.line,
            }
            for match in matches
        ],
        "count": len(matches),
    }


def inspect_repository_metadata(
    ctx: RunContext["RepositoryToolContext"],
) -> dict[str, Any]:
    """Inspect repository metadata and common config files."""

    tool_context = get_tool_context(ctx)
    tool_context.record_tool_call("inspect_repository_metadata")
    db, runtime_paths, repository_connection_id = tool_context.require_repository()

    summary = repository_inspection.inspect_repository(
        db,
        runtime_paths,
        repository_connection_id,
        commit_sha=tool_context.commit_sha,
    )
    return {
        "repository_connection_id": summary.repository_connection_id,
        "commit_sha": summary.commit_sha,
        "branch": summary.branch,
        "files": summary.files,
        "config_files": summary.config_files,
        "github_workflows": summary.github_workflows,
    }


def get_repository_tools() -> list[Any]:
    return [
        list_repository_files,
        read_repository_file,
        search_repository_text,
        inspect_repository_metadata,
    ]


def get_tool_context(ctx: Any) -> RepositoryToolContext:
    deps = getattr(ctx, "deps", ctx)
    if not isinstance(deps, RepositoryToolContext):
        raise RepositoryToolError("Invalid repository tool context.")
    return deps


def direct_tool_context(context: RepositoryToolContext) -> SimpleNamespace:
    return SimpleNamespace(deps=context)


def bounded_positive_int(value: int, *, default: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < 1:
        return default
    return min(parsed, maximum)
