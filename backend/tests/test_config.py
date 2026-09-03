from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import Settings


def test_loki_settings_defaults_are_safe():
    settings = Settings(env_values={})

    assert settings.queue_mode == "local"
    assert settings.agent_runtime == "local"
    assert settings.storage_mode == "local"
    assert settings.cors_allowed_origins == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    assert settings.loki_username is None
    assert settings.loki_token is None
    assert settings.github_api_base_url == "https://api.github.com"
    assert settings.github_api_token is None
    assert settings.github_validation_timeout_seconds == 10
    assert settings.loki_query_timeout_seconds == 10
    assert settings.loki_max_query_window_minutes == 15
    assert settings.loki_default_lookback_minutes == 5
    assert settings.loki_default_limit == 100
    assert settings.loki_max_limit == 1000
    assert settings.incident_evidence_max_records == 100
    assert settings.agent_model_provider == "openai"
    assert settings.agent_model_name == "gpt-5-mini"
    assert settings.agent_model_api_key is None
    assert settings.agent_max_log_records == 20
    assert settings.agent_max_tool_calls == 20
    assert settings.agent_max_search_results == 50
    assert settings.agent_max_file_read_bytes == 200_000
    assert settings.agent_model_max_retries == 3
    assert settings.agent_model_retry_base_seconds == 1
    assert settings.agent_model_retry_max_seconds == 10
    assert settings.delivery_mode == "fake"
    assert settings.slack_delivery_mode == "fake"
    assert settings.ticket_delivery_mode == "fake"
    assert settings.slack_bot_token is None
    assert settings.slack_channel_id is None
    assert settings.ticket_provider == "github"
    assert settings.ticket_base_url is None
    assert settings.ticket_project_key is None
    assert settings.ticket_repository is None
    assert settings.ticket_api_token is None
    assert settings.github_validation_timeout == 10.0
    assert settings.loki_query_timeout == 10.0
    assert settings.loki_max_query_window == timedelta(minutes=15)
    assert settings.loki_default_lookback == timedelta(minutes=5)


def test_loki_settings_parse_environment_values():
    settings = Settings(
        env_values={
            "QUEUE_MODE": "sqs",
            "AGENT_RUNTIME": "agentcore",
            "STORAGE_MODE": "cloud",
            "LOKI_USERNAME": "123456",
            "LOKI_TOKEN": "secret",
            "GITHUB_API_BASE_URL": "https://github.example/api/v3/",
            "GITHUB_API_TOKEN": "github-secret",
            "GITHUB_VALIDATION_TIMEOUT_SECONDS": "15",
            "LOKI_QUERY_TIMEOUT_SECONDS": "30",
            "LOKI_MAX_QUERY_WINDOW_MINUTES": "60",
            "LOKI_DEFAULT_LOOKBACK_MINUTES": "10",
            "LOKI_DEFAULT_LIMIT": "250",
            "LOKI_MAX_LIMIT": "2000",
            "INCIDENT_EVIDENCE_MAX_RECORDS": "500",
            "AGENT_MODEL_PROVIDER": "anthropic",
            "AGENT_MODEL_NAME": "claude-sonnet-4-5",
            "AGENT_MODEL_API_KEY": "agent-secret",
            "AGENT_MAX_LOG_RECORDS": "25",
            "AGENT_MAX_TOOL_CALLS": "30",
            "AGENT_MAX_SEARCH_RESULTS": "75",
            "AGENT_MAX_FILE_READ_BYTES": "150000",
            "AGENT_MODEL_MAX_RETRIES": "5",
            "AGENT_MODEL_RETRY_BASE_SECONDS": "2",
            "AGENT_MODEL_RETRY_MAX_SECONDS": "20",
            "CORS_ALLOWED_ORIGINS": (
                "http://localhost:3000, http://127.0.0.1:3000"
            ),
            "DELIVERY_MODE": "real",
            "SLACK_DELIVERY_MODE": "fake",
            "TICKET_DELIVERY_MODE": "real",
            "SLACK_BOT_TOKEN": "xoxb-secret",
            "SLACK_CHANNEL_ID": "C123456",
            "TICKET_PROVIDER": "jira",
            "TICKET_BASE_URL": "https://example.atlassian.net",
            "TICKET_PROJECT_KEY": "OPS",
            "TICKET_REPOSITORY": "owner/repo",
            "TICKET_API_TOKEN": "ticket-secret",
        }
    )

    assert settings.queue_mode == "sqs"
    assert settings.agent_runtime == "agentcore"
    assert settings.storage_mode == "cloud"
    assert settings.cors_allowed_origins == [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    assert settings.loki_username == "123456"
    assert settings.loki_token == "secret"
    assert settings.github_api_base_url == "https://github.example/api/v3"
    assert settings.github_api_token == "github-secret"
    assert settings.github_validation_timeout_seconds == 15
    assert settings.loki_query_timeout_seconds == 30
    assert settings.loki_max_query_window_minutes == 60
    assert settings.loki_default_lookback_minutes == 10
    assert settings.loki_default_limit == 250
    assert settings.loki_max_limit == 2000
    assert settings.incident_evidence_max_records == 500
    assert settings.agent_model_provider == "anthropic"
    assert settings.agent_model_name == "claude-sonnet-4-5"
    assert settings.agent_model_api_key == "agent-secret"
    assert settings.agent_max_log_records == 25
    assert settings.agent_max_tool_calls == 30
    assert settings.agent_max_search_results == 75
    assert settings.agent_max_file_read_bytes == 150_000
    assert settings.agent_model_max_retries == 5
    assert settings.agent_model_retry_base_seconds == 2
    assert settings.agent_model_retry_max_seconds == 20
    assert settings.delivery_mode == "real"
    assert settings.slack_delivery_mode == "fake"
    assert settings.ticket_delivery_mode == "real"
    assert settings.slack_bot_token == "xoxb-secret"
    assert settings.slack_channel_id == "C123456"
    assert settings.ticket_provider == "jira"
    assert settings.ticket_base_url == "https://example.atlassian.net"
    assert settings.ticket_project_key == "OPS"
    assert settings.ticket_repository == "owner/repo"
    assert settings.ticket_api_token == "ticket-secret"


def test_cors_allowed_origins_can_be_disabled():
    settings = Settings(env_values={"CORS_ALLOWED_ORIGINS": ""})

    assert settings.cors_allowed_origins == []


def test_runtime_mode_settings_normalize_choice_values():
    settings = Settings(
        env_values={
            "QUEUE_MODE": " SQS ",
            "AGENT_RUNTIME": " AGENTCORE ",
            "STORAGE_MODE": " CLOUD ",
        }
    )

    assert settings.queue_mode == "sqs"
    assert settings.agent_runtime == "agentcore"
    assert settings.storage_mode == "cloud"


@pytest.mark.parametrize(
    ("key", "value", "match"),
    [
        ("QUEUE_MODE", "memory", "QUEUE_MODE"),
        ("AGENT_RUNTIME", "pydantic-ai", "AGENT_RUNTIME"),
        ("STORAGE_MODE", "filesystem", "STORAGE_MODE"),
    ],
)
def test_runtime_mode_settings_reject_invalid_values(key, value, match):
    with pytest.raises(ValueError, match=match):
        Settings(env_values={key: value})


def test_delivery_channel_modes_default_to_global_delivery_mode():
    settings = Settings(env_values={"DELIVERY_MODE": "real"})

    assert settings.delivery_mode == "real"
    assert settings.slack_delivery_mode == "real"
    assert settings.ticket_delivery_mode == "real"


def test_delivery_settings_normalize_choice_values():
    settings = Settings(
        env_values={
            "DELIVERY_MODE": " REAL ",
            "SLACK_DELIVERY_MODE": " FAKE ",
            "TICKET_DELIVERY_MODE": " REAL ",
            "TICKET_PROVIDER": " LINEAR ",
        }
    )

    assert settings.delivery_mode == "real"
    assert settings.slack_delivery_mode == "fake"
    assert settings.ticket_delivery_mode == "real"
    assert settings.ticket_provider == "linear"


@pytest.mark.parametrize(
    ("key", "value", "match"),
    [
        ("DELIVERY_MODE", "dry-run", "DELIVERY_MODE"),
        ("SLACK_DELIVERY_MODE", "webhook", "SLACK_DELIVERY_MODE"),
        ("TICKET_DELIVERY_MODE", "disabled", "TICKET_DELIVERY_MODE"),
        ("TICKET_PROVIDER", "servicenow", "TICKET_PROVIDER"),
    ],
)
def test_delivery_settings_reject_invalid_choices(key, value, match):
    with pytest.raises(ValueError, match=match):
        Settings(env_values={key: value})


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("LOKI_QUERY_TIMEOUT_SECONDS", "0"),
        ("GITHUB_VALIDATION_TIMEOUT_SECONDS", "0"),
        ("LOKI_MAX_QUERY_WINDOW_MINUTES", "-1"),
        ("LOKI_DEFAULT_LOOKBACK_MINUTES", "abc"),
        ("LOKI_DEFAULT_LIMIT", "0"),
        ("LOKI_MAX_LIMIT", "-100"),
        ("INCIDENT_EVIDENCE_MAX_RECORDS", "nope"),
        ("AGENT_MAX_LOG_RECORDS", "0"),
        ("AGENT_MAX_TOOL_CALLS", "-1"),
        ("AGENT_MAX_SEARCH_RESULTS", "nope"),
        ("AGENT_MAX_FILE_READ_BYTES", "0"),
        ("AGENT_MODEL_MAX_RETRIES", "0"),
        ("AGENT_MODEL_RETRY_BASE_SECONDS", "-1"),
        ("AGENT_MODEL_RETRY_MAX_SECONDS", "nope"),
    ],
)
def test_loki_settings_reject_invalid_positive_ints(key, value):
    with pytest.raises(ValueError):
        Settings(env_values={key: value})


def test_loki_settings_reject_default_lookback_larger_than_max_window():
    with pytest.raises(ValueError, match="LOKI_DEFAULT_LOOKBACK_MINUTES"):
        Settings(
            env_values={
                "LOKI_DEFAULT_LOOKBACK_MINUTES": "30",
                "LOKI_MAX_QUERY_WINDOW_MINUTES": "15",
            }
        )


def test_loki_settings_reject_default_limit_larger_than_max_limit():
    with pytest.raises(ValueError, match="LOKI_DEFAULT_LIMIT"):
        Settings(
            env_values={
                "LOKI_DEFAULT_LIMIT": "1001",
                "LOKI_MAX_LIMIT": "1000",
            }
        )


def test_validate_loki_query_window_allows_bounded_window():
    settings = Settings(env_values={"LOKI_MAX_QUERY_WINDOW_MINUTES": "15"})
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 15, tzinfo=timezone.utc)

    settings.validate_loki_query_window(start, end)


def test_validate_loki_query_window_rejects_invalid_or_excessive_windows():
    settings = Settings(env_values={"LOKI_MAX_QUERY_WINDOW_MINUTES": "15"})
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="after start"):
        settings.validate_loki_query_window(start, start)

    with pytest.raises(ValueError, match="exceeds 15 minutes"):
        settings.validate_loki_query_window(start, start + timedelta(minutes=16))


def test_validate_loki_result_limit_defaults_and_rejects_unsafe_limits():
    settings = Settings(
        env_values={
            "LOKI_DEFAULT_LIMIT": "100",
            "LOKI_MAX_LIMIT": "1000",
        }
    )

    assert settings.validate_loki_result_limit() == 100
    assert settings.validate_loki_result_limit(500) == 500

    with pytest.raises(ValueError, match="greater than 0"):
        settings.validate_loki_result_limit(0)

    with pytest.raises(ValueError, match="exceeds 1000"):
        settings.validate_loki_result_limit(1001)
