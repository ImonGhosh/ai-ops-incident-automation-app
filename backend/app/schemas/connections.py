from datetime import datetime
from typing import Literal

from pydantic import Field, HttpUrl

from app.schemas.common import OrmModel

LokiDetectionMode = Literal["query_only", "query_plus_heuristics"]
DEFAULT_LOKI_DETECTION_MODE: LokiDetectionMode = "query_plus_heuristics"


class GitHubConnectionCreate(OrmModel):
    name: str = Field(min_length=1, max_length=200)
    owner: str = Field(min_length=1, max_length=200)
    repo: str = Field(min_length=1, max_length=200)
    default_branch: str = Field(default="main", min_length=1, max_length=200)


class GitHubConnectionResponse(OrmModel):
    id: str
    name: str
    provider: str
    owner: str
    repo: str
    default_branch: str
    connection_status: str
    last_sync_job_id: str | None = None
    created_at: datetime
    updated_at: datetime


class LokiConnectionCreate(OrmModel):
    name: str = Field(min_length=1, max_length=200)
    base_url: HttpUrl
    default_query: str = Field(min_length=1)
    default_detection_mode: LokiDetectionMode = DEFAULT_LOKI_DETECTION_MODE
    environment: str = Field(default="local", min_length=1, max_length=100)


class LokiConnectionDefaultsUpdate(OrmModel):
    default_query: str = Field(min_length=1)
    default_detection_mode: LokiDetectionMode


class LokiConnectionResponse(OrmModel):
    id: str
    name: str
    provider: str
    base_url: str
    default_query: str
    default_detection_mode: LokiDetectionMode
    environment: str
    connection_status: str
    created_at: datetime
    updated_at: datetime
