from datetime import datetime, timezone
import json
from typing import Any


QueuePayload = dict[str, Any]

REPO_SYNC_REQUESTED = "repo.sync.requested"
INCIDENT_ANALYSIS_REQUESTED = "incident.analysis.requested"


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_repo_sync_requested_message(
    job_id: str,
    repository_connection_id: str,
    requested_at: str | None = None,
) -> QueuePayload:
    return {
        "event_type": REPO_SYNC_REQUESTED,
        "job_id": job_id,
        "repository_connection_id": repository_connection_id,
        "requested_at": requested_at or utc_timestamp(),
    }


def build_incident_analysis_requested_message(
    job_id: str,
    incident_id: str,
    repository_connection_id: str | None,
    log_connection_id: str | None,
    requested_at: str | None = None,
) -> QueuePayload:
    return {
        "event_type": INCIDENT_ANALYSIS_REQUESTED,
        "job_id": job_id,
        "incident_id": incident_id,
        "repository_connection_id": repository_connection_id,
        "log_connection_id": log_connection_id,
        "requested_at": requested_at or utc_timestamp(),
    }


def serialize_queue_message(payload: QueuePayload) -> str:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)

