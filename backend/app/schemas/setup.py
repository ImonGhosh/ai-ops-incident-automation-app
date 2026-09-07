from datetime import datetime
from typing import Literal

from app.schemas.common import OrmModel
from app.schemas.connections import LokiDetectionMode
from app.schemas.deliveries import TicketProvider
from app.schemas.runtime import RuntimeStatusResponse


class SetupGitHubConnectionStatus(OrmModel):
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


class SetupLokiConnectionStatus(OrmModel):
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


class SetupJobStatus(OrmModel):
    id: str
    job_type: str
    status: str
    resource_type: str | None = None
    resource_id: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class SetupRepositorySnapshotStatus(OrmModel):
    id: str
    repository_connection_id: str
    branch: str | None = None
    commit_sha: str | None = None
    status: str
    job_id: str | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class SetupDeliveryStatus(OrmModel):
    delivery_type: Literal["slack", "ticket"]
    mode: str
    configured: bool
    provider: TicketProvider | Literal["slack"] | None = None
    target: str | None = None


class SetupReadinessStatus(OrmModel):
    backend_ready: bool
    repository_configured: bool
    loki_configured: bool
    loki_credentials_configured: bool
    repository_synced: bool
    repository_snapshot_files_available: bool
    detection_ready: bool
    analysis_ready: bool
    delivery_ready: bool
    full_workflow_ready: bool


class SetupWorkerAutomationStatus(OrmModel):
    execution_mode: Literal["terminal_driven", "cloud"]
    ui_controls_workers: bool
    required_workers: list[str]
    automated_loki_detection_supported: bool


class SetupStatusResponse(OrmModel):
    runtime: RuntimeStatusResponse
    github_connection_count: int
    loki_connection_count: int
    repository: SetupGitHubConnectionStatus | None = None
    loki: SetupLokiConnectionStatus | None = None
    latest_repo_sync_job: SetupJobStatus | None = None
    latest_repository_snapshot: SetupRepositorySnapshotStatus | None = None
    slack: SetupDeliveryStatus
    ticket: SetupDeliveryStatus
    readiness: SetupReadinessStatus
    worker_automation: SetupWorkerAutomationStatus
