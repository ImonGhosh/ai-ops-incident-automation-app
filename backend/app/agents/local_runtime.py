from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
import json
import os
from typing import Any

from sqlalchemy.orm import Session
from tenacity import (
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)
from tenacity.nap import sleep as tenacity_sleep

from app.agents.models import IncidentAnalysisInput, IncidentAnalysisOutput
from app.agents.runtime import (
    AgentRuntimeConfigurationError,
    AgentRuntimeExecutionError,
    validate_runtime_output,
)
from app.agents.tools import RepositoryToolContext, get_repository_tools
from app.core.config import Settings, settings as default_settings
from app.core.runtime_paths import RuntimePaths


SUPPORTED_AGENT_MODEL_PROVIDERS = {
    "openai",
    "anthropic",
    "google",
    "groq",
    "mistral",
    "bedrock",
    "test",
}
PROVIDER_API_KEY_ENV_VARS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "google": "GOOGLE_API_KEY",
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
}
RETRYABLE_HTTP_STATUS_CODES = {408, 409, 425, 429, 500, 502, 503, 504}
RETRYABLE_ERROR_MESSAGE_PARTS = (
    "timeout",
    "timed out",
    "rate limit",
    "too many requests",
    "temporarily unavailable",
    "temporary failure",
    "service unavailable",
    "server error",
    "connection reset",
    "connection aborted",
)

AgentFactory = Callable[..., Any]
RetrySleep = Callable[[float], None]

SYSTEM_PROMPT = """
You are an incident analysis agent for an AI-Ops backend.

Use the incident logs as the primary evidence. Use repository tools only when
repository context is available and only to gather code or config evidence.
Do not invent files, functions, or causes. If evidence is incomplete, return a
low-confidence analysis with clear caveats. Cite evidence using log sources like
logs.json#records[0] and repository-relative file paths. Return only the
structured analysis output required by the schema.
""".strip()


class LocalAgentRuntime:
    runtime_name = "local"

    def __init__(
        self,
        *,
        db: Session | None = None,
        runtime_paths: RuntimePaths | None = None,
        app_settings: Settings | None = None,
        agent_factory: AgentFactory | None = None,
        retry_sleep: RetrySleep = tenacity_sleep,
    ) -> None:
        self.db = db
        self.runtime_paths = runtime_paths
        self.settings = app_settings or default_settings
        self.agent_factory = agent_factory or default_agent_factory
        self.retry_sleep = retry_sleep
        self.last_tool_calls: list[str] = []
        self.model_provider = normalize_model_provider(
            self.settings.agent_model_provider
        )
        self.model_name = self.settings.agent_model_name.strip()
        validate_model_configuration(self.settings)

    def analyze_incident(
        self,
        analysis_input: IncidentAnalysisInput,
    ) -> IncidentAnalysisOutput:
        self.last_tool_calls = []
        tool_context = self.build_tool_context(analysis_input)
        model_identifier = build_model_identifier(self.model_provider, self.model_name)
        agent = self.agent_factory(
            model=model_identifier,
            output_type=IncidentAnalysisOutput,
            deps_type=RepositoryToolContext,
            system_prompt=SYSTEM_PROMPT,
            tools=get_repository_tools(),
            defer_model_check=True,
        )

        prompt = build_analysis_prompt(analysis_input)
        try:
            with provider_api_key_environment(self.settings):
                result = self.run_agent_with_retries(agent, prompt, tool_context)
        except Exception as exc:
            self.last_tool_calls = tool_context.unique_tool_calls()
            raise AgentRuntimeExecutionError(str(exc)) from exc

        self.last_tool_calls = tool_context.unique_tool_calls()
        output = getattr(result, "output", result)
        return validate_runtime_output(
            output,
            expected_incident_id=analysis_input.incident.id,
        )

    def build_tool_context(
        self,
        analysis_input: IncidentAnalysisInput,
    ) -> RepositoryToolContext:
        repository = analysis_input.repository
        return RepositoryToolContext.from_analysis_context(
            db=self.db,
            runtime_paths=self.runtime_paths,
            repository_connection_id=(
                repository.repository_connection_id if repository is not None else None
            ),
            commit_sha=repository.snapshot.commit_sha if repository is not None else None,
            max_tool_calls=analysis_input.limits.max_tool_calls,
            max_search_results=analysis_input.limits.max_search_results,
            max_file_read_bytes=analysis_input.limits.max_file_read_bytes,
        )

    def run_agent_with_retries(
        self,
        agent: Any,
        prompt: str,
        tool_context: RepositoryToolContext,
    ) -> Any:
        retrying = Retrying(
            reraise=True,
            sleep=self.retry_sleep,
            stop=stop_after_attempt(self.settings.agent_model_max_retries),
            wait=wait_exponential_jitter(
                initial=self.settings.agent_model_retry_base_seconds,
                max=self.settings.agent_model_retry_max_seconds,
            ),
            retry=retry_if_exception(is_retryable_model_exception),
        )
        return retrying(agent.run_sync, prompt, deps=tool_context)


def default_agent_factory(**kwargs: Any) -> Any:
    try:
        from pydantic_ai import Agent
    except ImportError as exc:
        raise AgentRuntimeConfigurationError(
            "PydanticAI is not installed. Install backend requirements before "
            "running LocalAgentRuntime."
        ) from exc
    return Agent(**kwargs)


def build_analysis_prompt(analysis_input: IncidentAnalysisInput) -> str:
    payload = analysis_input.model_dump(mode="json")
    payload["repository_tooling"] = (
        "available" if analysis_input.repository is not None else "unavailable"
    )
    return (
        "Analyze this incident and return a structured IncidentAnalysisOutput.\n\n"
        + json.dumps(payload, indent=2, sort_keys=True)
    )


def normalize_model_provider(provider: str) -> str:
    return provider.strip().lower()


def build_model_identifier(provider: str, model_name: str) -> str:
    if provider == "test":
        return model_name
    if ":" in model_name:
        return model_name
    return f"{provider}:{model_name}"


def validate_model_configuration(app_settings: Settings) -> None:
    provider = normalize_model_provider(app_settings.agent_model_provider)
    if provider not in SUPPORTED_AGENT_MODEL_PROVIDERS:
        raise AgentRuntimeConfigurationError(
            f"Unsupported agent model provider: {app_settings.agent_model_provider}"
        )
    if not app_settings.agent_model_name.strip():
        raise AgentRuntimeConfigurationError("AGENT_MODEL_NAME must not be empty.")
    if provider != "test" and not app_settings.agent_model_api_key:
        raise AgentRuntimeConfigurationError(
            "AGENT_MODEL_API_KEY is required for LocalAgentRuntime."
        )


def is_retryable_model_exception(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True

    status_code = extract_exception_status_code(exc)
    if status_code in RETRYABLE_HTTP_STATUS_CODES:
        return True

    class_name = exc.__class__.__name__.lower()
    message = str(exc).lower()
    return any(
        part in class_name or part in message
        for part in RETRYABLE_ERROR_MESSAGE_PARTS
    )


def extract_exception_status_code(exc: BaseException) -> int | None:
    for candidate in (
        getattr(exc, "status_code", None),
        getattr(exc, "code", None),
        getattr(getattr(exc, "response", None), "status_code", None),
    ):
        if isinstance(candidate, int):
            return candidate
    return None


@contextmanager
def provider_api_key_environment(app_settings: Settings):
    provider = normalize_model_provider(app_settings.agent_model_provider)
    env_var = PROVIDER_API_KEY_ENV_VARS.get(provider)
    api_key = app_settings.agent_model_api_key

    if not env_var or not api_key:
        yield
        return

    previous_value = os.environ.get(env_var)
    os.environ[env_var] = api_key
    try:
        yield
    finally:
        if previous_value is None:
            os.environ.pop(env_var, None)
        else:
            os.environ[env_var] = previous_value
