from datetime import datetime
from typing import Any

from pydantic import Field

from app.schemas.common import OrmModel


class JobResponse(OrmModel):
    id: str
    job_type: str
    status: str
    resource_type: str | None = None
    resource_id: str | None = None
    sqs_message_id: str | None = None
    payload_json: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class JobCreateInternal(OrmModel):
    job_type: str = Field(min_length=1, max_length=100)
    resource_type: str | None = Field(default=None, max_length=100)
    resource_id: str | None = Field(default=None, max_length=36)
    payload: dict[str, Any] | None = None


class RepoSyncJobResponse(OrmModel):
    job_id: str
    status: str
    repository_connection_id: str
    sqs_message_id: str | None = None
