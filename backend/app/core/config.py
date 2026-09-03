from datetime import datetime, timedelta
from functools import lru_cache
import os
from pathlib import Path


def _load_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _env_positive_int(
    env_values: dict[str, str],
    key: str,
    default: int,
) -> int:
    raw_value = env_values.get(key)
    if raw_value is None or raw_value == "":
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{key} must be an integer.") from exc
    if value <= 0:
        raise ValueError(f"{key} must be greater than 0.")
    return value


def _env_choice(
    env_values: dict[str, str],
    key: str,
    default: str,
    allowed_values: set[str],
) -> str:
    raw_value = env_values.get(key)
    value = default if raw_value is None or raw_value == "" else raw_value
    normalized = value.strip().lower()
    if normalized not in allowed_values:
        allowed = ", ".join(sorted(allowed_values))
        raise ValueError(f"{key} must be one of: {allowed}.")
    return normalized


def _env_csv_list(
    env_values: dict[str, str],
    key: str,
    default: list[str],
) -> list[str]:
    raw_value = env_values.get(key)
    if raw_value is None:
        return default
    return [item.strip() for item in raw_value.split(",") if item.strip()]


class Settings:
    def __init__(self, env_values: dict[str, str] | None = None) -> None:
        if env_values is None:
            env_values = {
                **_load_env_file(Path("backend/.env")),
                **_load_env_file(Path(".env")),
                **os.environ,
            }

        self.app_name = env_values.get("APP_NAME", "ai-ops-incident-backend")
        self.app_env = env_values.get("APP_ENV", "local")
        self.queue_mode = _env_choice(
            env_values,
            "QUEUE_MODE",
            "local",
            {"local", "sqs"},
        )
        self.agent_runtime = _env_choice(
            env_values,
            "AGENT_RUNTIME",
            "local",
            {"local", "agentcore"},
        )
        self.storage_mode = _env_choice(
            env_values,
            "STORAGE_MODE",
            "local",
            {"local", "cloud"},
        )
        self.worker_mode = _env_choice(
            env_values,
            "WORKER_MODE",
            "terminal_driven",
            {"terminal_driven", "cloud"},
        )
        self.api_version = env_values.get("API_VERSION", "v1")
        self.app_version = env_values.get("APP_VERSION", "0.1.0")
        self.database_url = env_values.get(
            "DATABASE_URL", "sqlite:///./runtime/backend.sqlite3"
        )
        self.runtime_root = Path(env_values.get("RUNTIME_ROOT", "./runtime"))
        self.aws_region = env_values.get("AWS_REGION", "us-east-1")
        self.sqs_queue_url = env_values.get("SQS_QUEUE_URL") or None
        self.sqs_endpoint_url = env_values.get("SQS_ENDPOINT_URL") or None
        self.log_level = env_values.get("LOG_LEVEL", "INFO")
        self.cors_allowed_origins = _env_csv_list(
            env_values,
            "CORS_ALLOWED_ORIGINS",
            [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            ],
        )
        self.loki_username = env_values.get("LOKI_USERNAME") or None
        self.loki_token = env_values.get("LOKI_TOKEN") or None
        self.github_api_base_url = env_values.get(
            "GITHUB_API_BASE_URL",
            "https://api.github.com",
        ).rstrip("/")
        self.github_api_token = (
            env_values.get("GITHUB_API_TOKEN") or env_values.get("GITHUB_TOKEN") or None
        )
        self.github_validation_timeout_seconds = _env_positive_int(
            env_values,
            "GITHUB_VALIDATION_TIMEOUT_SECONDS",
            10,
        )
        self.loki_query_timeout_seconds = _env_positive_int(
            env_values,
            "LOKI_QUERY_TIMEOUT_SECONDS",
            10,
        )
        self.loki_max_query_window_minutes = _env_positive_int(
            env_values,
            "LOKI_MAX_QUERY_WINDOW_MINUTES",
            15,
        )
        self.loki_default_lookback_minutes = _env_positive_int(
            env_values,
            "LOKI_DEFAULT_LOOKBACK_MINUTES",
            5,
        )
        self.loki_default_limit = _env_positive_int(
            env_values,
            "LOKI_DEFAULT_LIMIT",
            100,
        )
        self.loki_max_limit = _env_positive_int(
            env_values,
            "LOKI_MAX_LIMIT",
            1000,
        )
        self.incident_evidence_max_records = _env_positive_int(
            env_values,
            "INCIDENT_EVIDENCE_MAX_RECORDS",
            100,
        )
        self.agent_model_provider = env_values.get("AGENT_MODEL_PROVIDER", "openai")
        self.agent_model_name = env_values.get("AGENT_MODEL_NAME", "gpt-5-mini")
        self.agent_model_api_key = env_values.get("AGENT_MODEL_API_KEY") or None
        self.agent_max_log_records = _env_positive_int(
            env_values,
            "AGENT_MAX_LOG_RECORDS",
            20,
        )
        self.agent_max_tool_calls = _env_positive_int(
            env_values,
            "AGENT_MAX_TOOL_CALLS",
            20,
        )
        self.agent_max_search_results = _env_positive_int(
            env_values,
            "AGENT_MAX_SEARCH_RESULTS",
            50,
        )
        self.agent_max_file_read_bytes = _env_positive_int(
            env_values,
            "AGENT_MAX_FILE_READ_BYTES",
            200_000,
        )
        self.agent_model_max_retries = _env_positive_int(
            env_values,
            "AGENT_MODEL_MAX_RETRIES",
            3,
        )
        self.agent_model_retry_base_seconds = _env_positive_int(
            env_values,
            "AGENT_MODEL_RETRY_BASE_SECONDS",
            1,
        )
        self.agent_model_retry_max_seconds = _env_positive_int(
            env_values,
            "AGENT_MODEL_RETRY_MAX_SECONDS",
            10,
        )
        self.delivery_mode = _env_choice(
            env_values,
            "DELIVERY_MODE",
            "fake",
            {"fake", "real"},
        )
        self.slack_delivery_mode = _env_choice(
            env_values,
            "SLACK_DELIVERY_MODE",
            self.delivery_mode,
            {"fake", "real"},
        )
        self.ticket_delivery_mode = _env_choice(
            env_values,
            "TICKET_DELIVERY_MODE",
            self.delivery_mode,
            {"fake", "real"},
        )
        self.slack_bot_token = env_values.get("SLACK_BOT_TOKEN") or None
        self.slack_channel_id = env_values.get("SLACK_CHANNEL_ID") or None
        self.ticket_provider = _env_choice(
            env_values,
            "TICKET_PROVIDER",
            "github",
            {"github", "jira", "linear"},
        )
        self.ticket_base_url = env_values.get("TICKET_BASE_URL") or None
        self.ticket_project_key = env_values.get("TICKET_PROJECT_KEY") or None
        self.ticket_repository = env_values.get("TICKET_REPOSITORY") or None
        self.ticket_api_token = env_values.get("TICKET_API_TOKEN") or None
        if self.loki_default_lookback_minutes > self.loki_max_query_window_minutes:
            raise ValueError(
                "LOKI_DEFAULT_LOOKBACK_MINUTES must be less than or equal to "
                "LOKI_MAX_QUERY_WINDOW_MINUTES."
            )
        if self.loki_default_limit > self.loki_max_limit:
            raise ValueError(
                "LOKI_DEFAULT_LIMIT must be less than or equal to LOKI_MAX_LIMIT."
            )

    @property
    def loki_query_timeout(self) -> float:
        return float(self.loki_query_timeout_seconds)

    @property
    def github_validation_timeout(self) -> float:
        return float(self.github_validation_timeout_seconds)

    @property
    def loki_max_query_window(self) -> timedelta:
        return timedelta(minutes=self.loki_max_query_window_minutes)

    @property
    def loki_default_lookback(self) -> timedelta:
        return timedelta(minutes=self.loki_default_lookback_minutes)

    def validate_loki_query_window(self, start: datetime, end: datetime) -> None:
        if end <= start:
            raise ValueError("Loki query end time must be after start time.")
        if end - start > self.loki_max_query_window:
            raise ValueError(
                "Loki query window exceeds "
                f"{self.loki_max_query_window_minutes} minutes."
            )

    def validate_loki_result_limit(self, limit: int | None = None) -> int:
        resolved_limit = self.loki_default_limit if limit is None else limit
        if resolved_limit <= 0:
            raise ValueError("Loki query limit must be greater than 0.")
        if resolved_limit > self.loki_max_limit:
            raise ValueError(f"Loki query limit exceeds {self.loki_max_limit}.")
        return resolved_limit


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
