from app.core.config import Settings
from app.schemas.runtime import RuntimeStatusResponse


def build_runtime_status(settings: Settings) -> RuntimeStatusResponse:
    return RuntimeStatusResponse(
        app_name=settings.app_name,
        app_version=settings.app_version,
        environment=settings.app_env,
        api_version=settings.api_version,
        runtime_profile=settings.runtime_profile,
        queue_mode=settings.queue_mode,
        queue_configured=is_queue_configured(settings),
        agent_runtime=settings.agent_runtime,
        agent_configured=is_agent_configured(settings),
        storage_mode=settings.storage_mode,
        storage_configured=is_storage_configured(settings),
        delivery_mode=settings.delivery_mode,
        slack_delivery_mode=settings.slack_delivery_mode,
        slack_configured=is_slack_delivery_configured(settings),
        ticket_delivery_mode=settings.ticket_delivery_mode,
        ticket_provider=settings.ticket_provider,
        ticket_configured=is_ticket_delivery_configured(settings),
        loki_credentials_configured=are_loki_credentials_configured(settings),
    )


def is_queue_configured(settings: Settings) -> bool:
    if settings.queue_mode == "local":
        return True
    return bool(settings.sqs_queue_url)


def is_agent_configured(settings: Settings) -> bool:
    if settings.agent_runtime == "local":
        return bool(settings.agent_model_api_key)
    return False


def is_storage_configured(settings: Settings) -> bool:
    return settings.storage_mode == "local"


def is_slack_delivery_configured(settings: Settings) -> bool:
    if not settings.slack_channel_id:
        return False
    if settings.slack_delivery_mode == "fake":
        return True
    return bool(settings.slack_bot_token)


def is_ticket_delivery_configured(settings: Settings) -> bool:
    if settings.ticket_provider == "github":
        target_configured = bool(settings.ticket_repository)
    else:
        target_configured = bool(settings.ticket_project_key)

    if not target_configured:
        return False
    if settings.ticket_delivery_mode == "fake":
        return True
    return bool(settings.ticket_api_token)


def are_loki_credentials_configured(settings: Settings) -> bool:
    return bool(settings.loki_username and settings.loki_token)
