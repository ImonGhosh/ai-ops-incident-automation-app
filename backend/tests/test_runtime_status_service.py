from app.core.config import Settings
from app.services.runtime_status_service import build_runtime_status


def test_runtime_status_reports_default_local_modes():
    status = build_runtime_status(Settings(env_values={}))

    assert status.app_name == "ai-ops-incident-backend"
    assert status.app_version == "0.1.0"
    assert status.environment == "local"
    assert status.api_version == "v1"
    assert status.runtime_profile == "local-dev"
    assert status.queue_mode == "local"
    assert status.queue_configured is True
    assert status.agent_runtime == "local"
    assert status.agent_configured is False
    assert status.storage_mode == "local"
    assert status.storage_configured is True
    assert status.delivery_mode == "fake"
    assert status.slack_delivery_mode == "fake"
    assert status.slack_configured is False
    assert status.ticket_delivery_mode == "fake"
    assert status.ticket_provider == "github"
    assert status.ticket_configured is False
    assert status.loki_credentials_configured is False


def test_runtime_status_reports_configured_real_modes_without_secrets():
    settings = Settings(
        env_values={
            "APP_NAME": "custom-backend",
            "APP_ENV": "dev",
            "APP_VERSION": "1.2.3",
            "API_VERSION": "v9",
            "RUNTIME_PROFILE": "aws-dev",
            "QUEUE_MODE": "sqs",
            "SQS_QUEUE_URL": "https://sqs.example.com/queue",
            "AGENT_RUNTIME": "local",
            "AGENT_MODEL_API_KEY": "agent-secret",
            "STORAGE_MODE": "local",
            "DELIVERY_MODE": "real",
            "SLACK_DELIVERY_MODE": "real",
            "SLACK_BOT_TOKEN": "xoxb-secret",
            "SLACK_CHANNEL_ID": "C123456",
            "TICKET_DELIVERY_MODE": "real",
            "TICKET_PROVIDER": "github",
            "TICKET_REPOSITORY": "owner/repo",
            "TICKET_API_TOKEN": "ticket-secret",
            "LOKI_USERNAME": "123456",
            "LOKI_TOKEN": "loki-secret",
        }
    )

    status = build_runtime_status(settings)
    serialized = status.model_dump()

    assert status.app_name == "custom-backend"
    assert status.environment == "dev"
    assert status.app_version == "1.2.3"
    assert status.api_version == "v9"
    assert status.runtime_profile == "aws-dev"
    assert status.queue_mode == "sqs"
    assert status.queue_configured is True
    assert status.agent_configured is True
    assert status.storage_configured is True
    assert status.delivery_mode == "real"
    assert status.slack_configured is True
    assert status.ticket_configured is True
    assert status.loki_credentials_configured is True
    assert "agent-secret" not in str(serialized)
    assert "xoxb-secret" not in str(serialized)
    assert "ticket-secret" not in str(serialized)
    assert "loki-secret" not in str(serialized)


def test_runtime_status_reports_unconfigured_sqs_and_cloud_storage():
    status = build_runtime_status(
        Settings(
            env_values={
                "QUEUE_MODE": "sqs",
                "AGENT_RUNTIME": "agentcore",
                "STORAGE_MODE": "cloud",
            }
        )
    )

    assert status.queue_configured is False
    assert status.agent_configured is False
    assert status.storage_configured is False


def test_runtime_status_fake_delivery_requires_targets_not_tokens():
    status = build_runtime_status(
        Settings(
            env_values={
                "SLACK_DELIVERY_MODE": "fake",
                "SLACK_CHANNEL_ID": "C123456",
                "TICKET_DELIVERY_MODE": "fake",
                "TICKET_PROVIDER": "github",
                "TICKET_REPOSITORY": "owner/repo",
            }
        )
    )

    assert status.slack_configured is True
    assert status.ticket_configured is True
