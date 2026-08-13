from pathlib import Path

import pytest

from app.repositories.guardrails import (
    RepositoryAccessError,
    ensure_file_size_within_limit,
    ensure_path_is_not_excluded,
    ensure_search_result_limit,
    is_excluded_repository_path,
    read_text_file_with_guardrails,
    resolve_snapshot_path,
)


def create_snapshot(tmp_path: Path) -> Path:
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    (snapshot / "README.md").write_text("# Demo\n", encoding="utf-8")
    (snapshot / "app").mkdir()
    (snapshot / "app" / "main.py").write_text("print('hello')\n", encoding="utf-8")
    return snapshot


def test_resolve_snapshot_path_allows_safe_relative_file_path(tmp_path):
    snapshot = create_snapshot(tmp_path)

    resolved = resolve_snapshot_path(snapshot, "app/main.py")

    assert resolved == (snapshot / "app" / "main.py").resolve()


@pytest.mark.parametrize(
    "unsafe_path",
    [
        Path("C:/Windows/system32/drivers/etc/hosts"),
        Path("/etc/passwd"),
    ],
)
def test_resolve_snapshot_path_rejects_absolute_paths(tmp_path, unsafe_path: Path):
    snapshot = create_snapshot(tmp_path)

    with pytest.raises(RepositoryAccessError, match="relative"):
        resolve_snapshot_path(snapshot, unsafe_path)


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "../secret.txt",
        "app/../../secret.txt",
        Path("..") / "secret.txt",
    ],
)
def test_resolve_snapshot_path_rejects_traversal(tmp_path, unsafe_path: str | Path):
    snapshot = create_snapshot(tmp_path)

    with pytest.raises(RepositoryAccessError, match="traversal"):
        resolve_snapshot_path(snapshot, unsafe_path)


def test_resolve_snapshot_path_rejects_symlink_escape(tmp_path):
    snapshot = create_snapshot(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret\n", encoding="utf-8")
    symlink_path = snapshot / "link"
    try:
        symlink_path.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlink creation is not available in this environment: {exc}")

    with pytest.raises(RepositoryAccessError, match="escaped"):
        resolve_snapshot_path(snapshot, "link/secret.txt")


@pytest.mark.parametrize(
    "excluded_path",
    [
        ".git/config",
        ".env",
        ".venv/pyvenv.cfg",
        "venv/pyvenv.cfg",
        "node_modules/package/index.js",
        "__pycache__/main.pyc",
        ".pytest_cache/v/cache/nodeids",
        ".mypy_cache/meta.json",
        ".ruff_cache/CACHEDIR.TAG",
        "dist/app.js",
        "build/app.js",
        "app/main.pyc",
    ],
)
def test_excluded_repository_paths_are_rejected(excluded_path: str):
    assert is_excluded_repository_path(excluded_path)

    with pytest.raises(RepositoryAccessError, match="excluded"):
        ensure_path_is_not_excluded(excluded_path)


def test_read_text_file_with_guardrails_reads_safe_text_file(tmp_path):
    snapshot = create_snapshot(tmp_path)

    content = read_text_file_with_guardrails(snapshot, "README.md")

    assert content == "# Demo\n"


def test_read_text_file_with_guardrails_rejects_large_file(tmp_path):
    snapshot = create_snapshot(tmp_path)
    large_file = snapshot / "large.log"
    large_file.write_text("x" * 11, encoding="utf-8")

    with pytest.raises(RepositoryAccessError, match="too large"):
        read_text_file_with_guardrails(snapshot, "large.log", max_bytes=10)


def test_ensure_file_size_within_limit_rejects_invalid_limit(tmp_path):
    snapshot = create_snapshot(tmp_path)

    with pytest.raises(RepositoryAccessError, match="positive"):
        ensure_file_size_within_limit(snapshot / "README.md", max_bytes=0)


def test_read_text_file_with_guardrails_rejects_binary_file(tmp_path):
    snapshot = create_snapshot(tmp_path)
    binary_file = snapshot / "image.bin"
    binary_file.write_bytes(b"abc\x00def")

    with pytest.raises(RepositoryAccessError, match="binary"):
        read_text_file_with_guardrails(snapshot, "image.bin")


def test_read_text_file_with_guardrails_rejects_directories(tmp_path):
    snapshot = create_snapshot(tmp_path)

    with pytest.raises(RepositoryAccessError, match="not a file"):
        read_text_file_with_guardrails(snapshot, "app")


def test_ensure_search_result_limit_allows_counts_below_limit():
    ensure_search_result_limit(current_result_count=4, max_results=5)


def test_ensure_search_result_limit_rejects_counts_at_limit():
    with pytest.raises(RepositoryAccessError, match="limit"):
        ensure_search_result_limit(current_result_count=5, max_results=5)


def test_ensure_search_result_limit_rejects_invalid_limit():
    with pytest.raises(RepositoryAccessError, match="positive"):
        ensure_search_result_limit(current_result_count=0, max_results=0)
