from types import SimpleNamespace

import pytest
from pydantic_ai.tools import Tool

from app.agents.tools import (
    RepositoryToolContext,
    RepositoryToolError,
    direct_tool_context,
    get_repository_tools,
    inspect_repository_metadata,
    list_repository_files,
    read_repository_file,
    search_repository_text,
)
from app.core.runtime_paths import RuntimePaths
from app.schemas.connections import GitHubConnectionCreate
from app.services.connection_service import create_github_connection
from app.services.repository_snapshot_service import (
    create_repository_snapshot,
    mark_repository_snapshot_completed,
)


def build_context() -> RepositoryToolContext:
    return RepositoryToolContext.from_analysis_context(
        db=object(),
        runtime_paths=object(),
        repository_connection_id="repo-123",
        commit_sha="a" * 40,
        max_tool_calls=3,
        max_search_results=2,
        max_file_read_bytes=128,
    )


def build_real_repository_context(db_session, tmp_path) -> RepositoryToolContext:
    runtime_paths = RuntimePaths.from_root(tmp_path / "runtime")
    runtime_paths.ensure_directories()
    repository = create_github_connection(
        db_session,
        GitHubConnectionCreate(
            name="Demo Repo",
            owner="local",
            repo="demo_order_service",
        ),
    )
    commit_sha = "a" * 40
    snapshot_path = runtime_paths.repos / repository.id / "snapshots" / commit_sha
    snapshot_path.mkdir(parents=True)
    (snapshot_path / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (snapshot_path / ".env").write_text("SECRET=value\n", encoding="utf-8")
    snapshot = create_repository_snapshot(
        db_session,
        repository_connection_id=repository.id,
        branch="main",
    )
    mark_repository_snapshot_completed(
        db_session,
        snapshot,
        branch="main",
        commit_sha=commit_sha,
        local_path=str(snapshot_path),
    )
    return RepositoryToolContext.from_analysis_context(
        db=db_session,
        runtime_paths=runtime_paths,
        repository_connection_id=repository.id,
        commit_sha=commit_sha,
        max_tool_calls=5,
        max_search_results=2,
        max_file_read_bytes=128,
    )


def test_repository_tools_reject_missing_repository_context():
    context = RepositoryToolContext.from_analysis_context(
        db=None,
        runtime_paths=None,
        repository_connection_id=None,
        commit_sha=None,
        max_tool_calls=3,
        max_search_results=2,
        max_file_read_bytes=128,
    )

    with pytest.raises(RepositoryToolError, match="Repository context"):
        list_repository_files(direct_tool_context(context))


def test_repository_tools_enforce_tool_call_limit(monkeypatch):
    context = build_context()
    context.max_tool_calls = 1
    monkeypatch.setattr(
        "app.agents.tools.repository_inspection.list_files",
        lambda *args, **kwargs: [],
    )

    list_repository_files(direct_tool_context(context))

    with pytest.raises(RepositoryToolError, match="limit exceeded"):
        list_repository_files(direct_tool_context(context))


def test_repository_tool_context_records_unique_tool_calls():
    context = build_context()

    context.record_tool_call("search_repository_text")
    context.record_tool_call("search_repository_text")
    context.record_tool_call("read_repository_file")

    assert context.tool_call_count == 3
    assert context.unique_tool_calls() == [
        "search_repository_text",
        "read_repository_file",
    ]


def test_list_repository_files_uses_guarded_inspection(monkeypatch):
    context = build_context()
    calls = {}

    def fake_list_files(db, runtime_paths, repository_connection_id, **kwargs):
        calls["args"] = (db, runtime_paths, repository_connection_id)
        calls["kwargs"] = kwargs
        return [SimpleNamespace(path="app/main.py", size_bytes=42)]

    monkeypatch.setattr(
        "app.agents.tools.repository_inspection.list_files",
        fake_list_files,
    )

    result = list_repository_files(direct_tool_context(context), path="app", limit=10)

    assert result == {"files": [{"path": "app/main.py", "size_bytes": 42}], "count": 1}
    assert calls["args"][2] == "repo-123"
    assert calls["kwargs"]["commit_sha"] == "a" * 40
    assert calls["kwargs"]["path"] == "app"
    assert calls["kwargs"]["limit"] == 10


def test_read_repository_file_applies_file_read_limit(monkeypatch):
    context = build_context()
    calls = {}

    def fake_read_file(db, runtime_paths, repository_connection_id, **kwargs):
        calls["kwargs"] = kwargs
        return SimpleNamespace(path="app/main.py", content="print('ok')", size_bytes=11)

    monkeypatch.setattr(
        "app.agents.tools.repository_inspection.read_file",
        fake_read_file,
    )

    result = read_repository_file(direct_tool_context(context), "app/main.py")

    assert result["path"] == "app/main.py"
    assert result["content"] == "print('ok')"
    assert calls["kwargs"]["max_bytes"] == 128


def test_search_repository_text_applies_search_and_file_limits(monkeypatch):
    context = build_context()
    calls = {}

    def fake_search_text(db, runtime_paths, repository_connection_id, **kwargs):
        calls["kwargs"] = kwargs
        return [
            SimpleNamespace(path="app/main.py", line_number=7, line="raise RuntimeError")
        ]

    monkeypatch.setattr(
        "app.agents.tools.repository_inspection.search_text",
        fake_search_text,
    )

    result = search_repository_text(
        direct_tool_context(context),
        "RuntimeError",
        include_globs=["*.py"],
    )

    assert result["count"] == 1
    assert result["matches"][0]["line_number"] == 7
    assert calls["kwargs"]["max_results"] == 2
    assert calls["kwargs"]["max_file_bytes"] == 128
    assert calls["kwargs"]["include_globs"] == ["*.py"]


def test_inspect_repository_metadata_omits_local_path(monkeypatch):
    context = build_context()

    def fake_inspect_repository(*args, **kwargs):
        return SimpleNamespace(
            repository_connection_id="repo-123",
            commit_sha="a" * 40,
            branch="main",
            local_path="C:/runtime/repos/repo-123",
            files=["app/main.py"],
            config_files=["pyproject.toml"],
            github_workflows=[".github/workflows/test.yml"],
        )

    monkeypatch.setattr(
        "app.agents.tools.repository_inspection.inspect_repository",
        fake_inspect_repository,
    )

    result = inspect_repository_metadata(direct_tool_context(context))

    assert result["repository_connection_id"] == "repo-123"
    assert "local_path" not in result
    assert result["config_files"] == ["pyproject.toml"]


def test_repository_tools_enforce_repository_path_guardrails(db_session, tmp_path):
    context = build_real_repository_context(db_session, tmp_path)

    with pytest.raises(ValueError, match="traversal"):
        read_repository_file(direct_tool_context(context), "../secret.txt")

    with pytest.raises(ValueError, match="excluded"):
        read_repository_file(direct_tool_context(context), ".env")


def test_pydanticai_tool_schemas_hide_internal_run_context():
    for tool_function in get_repository_tools():
        schema = Tool(tool_function).function_schema.json_schema

        assert "ctx" not in schema.get("properties", {})
        assert schema.get("type") == "object"
