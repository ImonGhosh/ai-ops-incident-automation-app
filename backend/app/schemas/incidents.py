from datetime import datetime

from pydantic import Field

from app.agents.models import IncidentAnalysisOutput
from app.schemas.common import OrmModel
from app.schemas.deliveries import IncidentDeliveryStateResponse


class ManualIncidentTriggerRequest(OrmModel):
    title: str = Field(min_length=1, max_length=300)
    service_name: str = Field(min_length=1, max_length=200)
    environment: str = Field(default="local", min_length=1, max_length=100)
    severity: str = Field(default="medium", min_length=1, max_length=50)
    repository_connection_id: str | None = Field(default=None, max_length=36)
    log_connection_id: str | None = Field(default=None, max_length=36)
    summary: str | None = None


class IncidentResponse(OrmModel):
    id: str
    title: str
    service_name: str
    environment: str
    severity: str
    status: str
    fingerprint: str | None = None
    source_log_connection_id: str | None = None
    repository_connection_id: str | None = None
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    occurrence_count: int
    summary: str | None = None
    delivery_state: IncidentDeliveryStateResponse | None = None
    created_at: datetime
    updated_at: datetime


class ManualIncidentTriggerResponse(OrmModel):
    incident_id: str
    analysis_job_id: str
    status: str


class IncidentAnalysisTriggerResponse(OrmModel):
    incident_id: str
    job_id: str
    agent_run_id: str
    delivery_job_id: str | None = None
    status: str
    analysis_path: str
    tool_calls: list[str] = Field(default_factory=list)
    analysis: IncidentAnalysisOutput
