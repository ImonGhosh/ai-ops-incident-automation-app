from datetime import datetime

from app.schemas.common import OrmModel


class RepositorySnapshotResponse(OrmModel):
    id: str
    repository_connection_id: str
    branch: str | None = None
    commit_sha: str | None = None
    local_path: str | None = None
    status: str
    job_id: str | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class RepositoryFileEntryResponse(OrmModel):
    path: str
    size_bytes: int


class RepositoryFileContentResponse(OrmModel):
    path: str
    content: str
    size_bytes: int


class RepositorySearchMatchResponse(OrmModel):
    path: str
    line_number: int
    line: str


class RepositoryInspectionSummaryResponse(OrmModel):
    repository_connection_id: str
    commit_sha: str
    branch: str | None = None
    local_path: str
    files: list[str]
    config_files: list[str]
    github_workflows: list[str]
