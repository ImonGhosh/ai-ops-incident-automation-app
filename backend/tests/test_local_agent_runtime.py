import os
from types import SimpleNamespace

import pytest

from app.agents.local_runtime import (
    SYSTEM_PROMPT,
    LocalAgentRuntime,
    build_analysis_prompt,
    build_model_identifier,
    is_retryable_model_exception,
    provider_api_key_environment,
)
from app.agents.models import (
    AgentRuntimeLimits,
    AnalysisEvidenceItem,
    IncidentAnalysisIncidentContext,
    IncidentAnalysisInput,
    IncidentAnalysisOutput,
    RepositoryContext,
    RepositorySnapshotContext,
    SanitizedLogEvidenceRecord,
)
from app.agents.runtime import (
    AgentRuntimeConfigurationError,
    AgentRuntimeExecutionError,
    AgentRuntimeValidationError,
)
from app.agents.tools import RepositoryToolContext
from app.core.config import Settings


class FakeAgent:
    def __init__(
        self,
        output,
        raise_error: Exception | None = None,
        side_effects: list[object] | None = None,
        tool_calls: list[str] | None = None,
    ) -> None:
        self.output = output
        self.raise_error = raise_error
        self.side_effects = list(side_effects or [])
        self.tool_calls = list(tool_calls or [])
        self.calls = []

    def run_sync(self, prompt, *, deps):
        self.calls.append({"prompt": prompt, "deps": deps})
        for tool_call in self.tool_calls:
            deps.record_tool_call(tool_call)
        if self.side_effects:
            effect = self.side_effects.pop(0)
            if isinstance(effect, BaseException):
                raise effect
            return SimpleNamespace(output=effect)
        if self.raise_error is not None:
            raise self.raise_error
        return SimpleNamespace(output=self.output)


class CapturingAgentFactory:
    def __init__(self, agent: FakeAgent) -> None:
        self.agent = agent
        self.kwargs = None

    def __call__(self, **kwargs):
        self.kwargs = kwargs
        return self.agent


def build_settings(provider: str = "test", model_name: str = "unit-test-model"):
    return Settings(
        env_values={
            "AGENT_MODEL_PROVIDER": provider,
            "AGENT_MODEL_NAME": model_name,
            "AGENT_MAX_LOG_RECORDS": "20",
            "AGENT_MAX_TOOL_CALLS": "4",
            "AGENT_MAX_SEARCH_RESULTS": "3",
            "AGENT_MAX_FILE_READ_BYTES": "128",
            "AGENT_MODEL_MAX_RETRIES": "3",
            "AGENT_MODEL_RETRY_BASE_SECONDS": "1",
            "AGENT_MODEL_RETRY_MAX_SECONDS": "1",
        }
    )


def build_input(with_repository: bool = True) -> IncidentAnalysisInput:
    repository = None
    if with_repository:
        repository = RepositoryContext(
            repository_connection_id="repo-123",
            provider="github",
            owner="example",
            repo="demo-order-service",
            default_branch="main",
            snapshot=RepositorySnapshotContext(
                id="snapshot-123",
                repository_connection_id="repo-123",
                commit_sha="a" * 40,
                branch="main",
                snapshot_local_path="C:/runtime/repos/repo-123/snapshots/" + ("a" * 40),
            ),
            config_files=["pyproject.toml"],
        )

    return IncidentAnalysisInput(
        incident=IncidentAnalysisIncidentContext(
            id="incident-123",
            title="demo-order-service: RuntimeError",
            service_name="demo-order-service",
            environment="local",
            severity="high",
            status="queued",
            occurrence_count=1,
        ),
        logs=[
            SanitizedLogEvidenceRecord(
                source="logs.json#records[0]",
                severity_text="ERROR",
                service="demo-order-service",
                environment="local",
                message="RuntimeError raised",
                body="RuntimeError raised",
                error_type="RuntimeError",
            )
        ],
        repository=repository,
        limits=AgentRuntimeLimits(
            max_log_records=20,
            max_tool_calls=4,
            max_search_results=3,
            max_file_read_bytes=128,
        ),
    )


def build_output(incident_id: str = "incident-123") -> IncidentAnalysisOutput:
    return IncidentAnalysisOutput(
        incident_id=incident_id,
        summary="The demo service raised a runtime exception.",
        severity="high",
        confidence=0.8,
        suspected_root_cause="A controlled runtime exception was triggered.",
        evidence=[
            AnalysisEvidenceItem(
                type="log",
                source="logs.json#records[0]",
                detail="The log records a RuntimeError.",
            )
        ],
        recommended_actions=["Inspect the controlled error route."],
        slack_message="demo-order-service raised a high-severity RuntimeError.",
        ticket_title="demo-order-service RuntimeError",
        ticket_body="Investigate the controlled runtime exception route.",
    )


def test_local_runtime_invokes_agent_and_validates_output():
    fake_agent = FakeAgent(build_output())
    factory = CapturingAgentFactory(fake_agent)
    runtime = LocalAgentRuntime(
        db=object(),
        runtime_paths=object(),
        app_settings=build_settings(),
        agent_factory=factory,
    )

    output = runtime.analyze_incident(build_input())

    assert output.incident_id == "incident-123"
    assert factory.kwargs["model"] == "unit-test-model"
    assert factory.kwargs["output_type"] is IncidentAnalysisOutput
    assert factory.kwargs["deps_type"] is RepositoryToolContext
    assert factory.kwargs["system_prompt"] == SYSTEM_PROMPT
    assert len(factory.kwargs["tools"]) == 4
    assert fake_agent.calls
    assert "logs.json#records[0]" in fake_agent.calls[0]["prompt"]
    assert fake_agent.calls[0]["deps"].repository_connection_id == "repo-123"
    assert fake_agent.calls[0]["deps"].commit_sha == "a" * 40


def test_local_runtime_captures_unique_tool_calls():
    fake_agent = FakeAgent(
        build_output(),
        tool_calls=[
            "inspect_repository_metadata",
            "search_repository_text",
            "search_repository_text",
            "read_repository_file",
        ],
    )
    runtime = LocalAgentRuntime(
        db=object(),
        runtime_paths=object(),
        app_settings=build_settings(),
        agent_factory=CapturingAgentFactory(fake_agent),
    )

    runtime.analyze_incident(build_input())

    assert runtime.last_tool_calls == [
        "inspect_repository_metadata",
        "search_repository_text",
        "read_repository_file",
    ]


def test_local_runtime_allows_missing_repository_context():
    fake_agent = FakeAgent(build_output())
    runtime = LocalAgentRuntime(
        app_settings=build_settings(),
        agent_factory=CapturingAgentFactory(fake_agent),
    )

    runtime.analyze_incident(build_input(with_repository=False))

    deps = fake_agent.calls[0]["deps"]
    assert deps.repository_connection_id is None
    assert deps.db is None


def test_local_runtime_wraps_agent_execution_errors():
    fake_agent = FakeAgent(build_output(), raise_error=RuntimeError("model failed"))
    runtime = LocalAgentRuntime(
        app_settings=build_settings(),
        agent_factory=CapturingAgentFactory(fake_agent),
    )

    with pytest.raises(AgentRuntimeExecutionError, match="model failed"):
        runtime.analyze_incident(build_input())

    assert len(fake_agent.calls) == 1


def test_local_runtime_retries_transient_model_timeouts():
    fake_agent = FakeAgent(
        build_output(),
        side_effects=[
            TimeoutError("model request timed out"),
            build_output(),
        ],
    )
    runtime = LocalAgentRuntime(
        app_settings=build_settings(),
        agent_factory=CapturingAgentFactory(fake_agent),
        retry_sleep=lambda _: None,
    )

    output = runtime.analyze_incident(build_input())

    assert output.incident_id == "incident-123"
    assert len(fake_agent.calls) == 2


def test_local_runtime_fails_after_retry_attempts_are_exhausted():
    fake_agent = FakeAgent(
        build_output(),
        side_effects=[
            TimeoutError("model request timed out"),
            TimeoutError("model request timed out again"),
            build_output(),
        ],
    )
    runtime = LocalAgentRuntime(
        app_settings=build_settings(),
        agent_factory=CapturingAgentFactory(fake_agent),
        retry_sleep=lambda _: None,
    )
    runtime.settings.agent_model_max_retries = 2

    with pytest.raises(AgentRuntimeExecutionError, match="timed out again"):
        runtime.analyze_incident(build_input())

    assert len(fake_agent.calls) == 2


def test_retryable_model_exception_detection():
    class ProviderError(Exception):
        status_code = 429

    assert is_retryable_model_exception(TimeoutError("timed out"))
    assert is_retryable_model_exception(ConnectionError("connection reset"))
    assert is_retryable_model_exception(ProviderError("rate limited"))
    assert not is_retryable_model_exception(RuntimeError("invalid schema"))


def test_local_runtime_wraps_invalid_agent_output():
    runtime = LocalAgentRuntime(
        app_settings=build_settings(),
        agent_factory=CapturingAgentFactory(FakeAgent(build_output("other-incident"))),
    )

    with pytest.raises(AgentRuntimeValidationError, match="does not match"):
        runtime.analyze_incident(build_input())


def test_local_runtime_rejects_unsupported_provider():
    settings = Settings(
        env_values={
            "AGENT_MODEL_PROVIDER": "unsupported",
            "AGENT_MODEL_NAME": "model",
        }
    )

    with pytest.raises(AgentRuntimeConfigurationError, match="Unsupported"):
        LocalAgentRuntime(app_settings=settings, agent_factory=CapturingAgentFactory(FakeAgent(build_output())))


def test_local_runtime_requires_api_key_for_real_providers():
    settings = Settings(
        env_values={
            "AGENT_MODEL_PROVIDER": "openai",
            "AGENT_MODEL_NAME": "gpt-5-mini",
        }
    )

    with pytest.raises(AgentRuntimeConfigurationError, match="AGENT_MODEL_API_KEY"):
        LocalAgentRuntime(app_settings=settings, agent_factory=CapturingAgentFactory(FakeAgent(build_output())))


def test_build_model_identifier_prefixes_provider_when_needed():
    assert build_model_identifier("openai", "gpt-5-mini") == "openai:gpt-5-mini"
    assert build_model_identifier("openai", "openai:gpt-5-mini") == "openai:gpt-5-mini"
    assert build_model_identifier("test", "unit-test-model") == "unit-test-model"


def test_build_analysis_prompt_includes_repository_tooling_state():
    prompt = build_analysis_prompt(build_input(with_repository=False))

    assert "repository_tooling" in prompt
    assert "unavailable" in prompt
    assert "incident-123" in prompt


def test_provider_api_key_environment_temporarily_sets_provider_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(
        env_values={
            "AGENT_MODEL_PROVIDER": "openai",
            "AGENT_MODEL_NAME": "gpt-5-mini",
            "AGENT_MODEL_API_KEY": "secret-key",
        }
    )

    with provider_api_key_environment(settings):
        assert os.environ["OPENAI_API_KEY"] == "secret-key"

    assert "OPENAI_API_KEY" not in os.environ
