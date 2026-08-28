from app.schemas.common import OrmModel
from app.schemas.deliveries import TicketProvider


class RuntimeStatusResponse(OrmModel):
    app_name: str
    app_version: str
    environment: str
    api_version: str
    runtime_profile: str
    queue_mode: str
    queue_configured: bool
    agent_runtime: str
    agent_configured: bool
    storage_mode: str
    storage_configured: bool
    delivery_mode: str
    slack_delivery_mode: str
    slack_configured: bool
    ticket_delivery_mode: str
    ticket_provider: TicketProvider
    ticket_configured: bool
    loki_credentials_configured: bool
