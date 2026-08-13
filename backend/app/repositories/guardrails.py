from fnmatch import fnmatch
from pathlib import Path

DEFAULT_MAX_FILE_SIZE_BYTES = 1_000_000
DEFAULT_MAX_SEARCH_RESULTS = 100
TEXT_SAMPLE_BYTES = 8192

EXCLUDED_PART_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}
EXCLUDED_FILE_NAMES = {
    ".env",
}
EXCLUDED_GLOBS = {
    "*.pyc",
}


class RepositoryAccessError(ValueError):
    """Raised when repository snapshot access is unsafe or unsupported."""


def normalize_repository_relative_path(relative_path: str | Path) -> Path:
    path = Path(relative_path)
    if path.is_absolute() or path.drive or path.root:
        raise RepositoryAccessError("Repository paths must be relative.")
    if str(path).strip() in {"", "."}:
        raise RepositoryAccessError("Repository path must not be empty.")
    if any(part == ".." for part in path.parts):
        raise RepositoryAccessError("Repository path must not contain traversal.")
    return path


def resolve_snapshot_path(snapshot_root: Path, relative_path: str | Path) -> Path:
    safe_relative_path = normalize_repository_relative_path(relative_path)
    ensure_path_is_not_excluded(safe_relative_path)

    root = snapshot_root.resolve()
    target = (root / safe_relative_path).resolve()
    if not target.is_relative_to(root):
        raise RepositoryAccessError("Repository path escaped the snapshot root.")
    return target


def ensure_path_is_not_excluded(relative_path: str | Path) -> None:
    path = Path(relative_path)
    parts = [part.lower() for part in path.parts]
    if any(part in EXCLUDED_PART_NAMES for part in parts):
        raise RepositoryAccessError("Repository path is excluded.")

    file_name = path.name.lower()
    if file_name in EXCLUDED_FILE_NAMES:
        raise RepositoryAccessError("Repository file is excluded.")

    normalized = path.as_posix()
    normalized_lower = normalized.lower()
    if any(fnmatch(normalized_lower, pattern.lower()) for pattern in EXCLUDED_GLOBS):
        raise RepositoryAccessError("Repository file is excluded.")


def is_excluded_repository_path(relative_path: str | Path) -> bool:
    try:
        ensure_path_is_not_excluded(relative_path)
    except RepositoryAccessError:
        return True
    return False


def ensure_file_size_within_limit(
    file_path: Path,
    max_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
) -> None:
    if max_bytes < 1:
        raise RepositoryAccessError("Maximum file size must be positive.")
    file_size = file_path.stat().st_size
    if file_size > max_bytes:
        raise RepositoryAccessError(
            f"Repository file is too large: {file_size} bytes."
        )


def ensure_text_file(file_path: Path) -> None:
    if not file_path.is_file():
        raise RepositoryAccessError("Repository path is not a file.")

    sample = file_path.read_bytes()[:TEXT_SAMPLE_BYTES]
    if b"\x00" in sample:
        raise RepositoryAccessError("Repository file appears to be binary.")


def read_text_file_with_guardrails(
    snapshot_root: Path,
    relative_path: str | Path,
    max_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
) -> str:
    file_path = resolve_snapshot_path(snapshot_root, relative_path)
    ensure_text_file(file_path)
    ensure_file_size_within_limit(file_path, max_bytes=max_bytes)
    return file_path.read_text(encoding="utf-8")


def ensure_search_result_limit(
    current_result_count: int,
    max_results: int = DEFAULT_MAX_SEARCH_RESULTS,
) -> None:
    if max_results < 1:
        raise RepositoryAccessError("Maximum search results must be positive.")
    if current_result_count >= max_results:
        raise RepositoryAccessError("Repository search result limit was reached.")
