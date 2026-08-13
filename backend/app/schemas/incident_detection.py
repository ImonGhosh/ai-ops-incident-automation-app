from datetime import datetime

from pydantic import Field

from app.schemas.common import OrmModel


class LokiIncidentDetectionRequest(OrmModel):
    log_connection_id: str = Field(min_length=1, max_length=36)
    repository_connection_id: str | None = Field(default=None, max_length=36)
    query: str = Field(min_length=1)
    start: datetime
    end: datetime
    limit: int | None = Field(default=None, ge=1)
    detection_mode: str = Field(default="query_only")


class LokiIncidentDetectionResponse(OrmModel):
    created_incident_ids: list[str]
    updated_incident_ids: list[str]
    analysis_job_ids: list[str]
    matched_log_count: int
    fingerprint_count: int
