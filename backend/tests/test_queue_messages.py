import json

from app.queue.messages import (
    INCIDENT_ANALYSIS_REQUESTED,
    INCIDENT_DELIVERY_REQUESTED,
    REPO_SYNC_REQUESTED,
    build_incident_analysis_requested_message,
    build_incident_delivery_requested_message,
    build_repo_sync_requested_message,
    serialize_queue_message,
)
from app.services.job_service import JOB_TYPE_INCIDENT_DELIVERY


def test_build_repo_sync_requested_message_uses_contract_fields():
    message = build_repo_sync_requested_message(
        job_id="job-123",
        repository_connection_id="repo-123",
        requested_at="2026-08-22T10:00:00Z",
    )

    assert message == {
        "event_type": REPO_SYNC_REQUESTED,
        "job_id": "job-123",
        "repository_connection_id": "repo-123",
        "requested_at": "2026-08-22T10:00:00Z",
    }


def test_build_incident_analysis_requested_message_uses_contract_fields():
    message = build_incident_analysis_requested_message(
        job_id="job-123",
        incident_id="incident-123",
        repository_connection_id="repo-123",
        log_connection_id="log-123",
        requested_at="2026-08-22T10:00:00Z",
    )

    assert message == {
        "event_type": INCIDENT_ANALYSIS_REQUESTED,
        "job_id": "job-123",
        "incident_id": "incident-123",
        "repository_connection_id": "repo-123",
        "log_connection_id": "log-123",
        "requested_at": "2026-08-22T10:00:00Z",
    }


def test_build_incident_delivery_requested_message_defaults_to_both_targets():
    message = build_incident_delivery_requested_message(
        job_id="job-123",
        incident_id="incident-123",
        requested_at="2026-08-22T10:00:00Z",
    )

    assert message == {
        "event_type": INCIDENT_DELIVERY_REQUESTED,
        "job_id": "job-123",
        "incident_id": "incident-123",
        "deliver_slack": True,
        "deliver_ticket": True,
        "force_retry": False,
        "requested_at": "2026-08-22T10:00:00Z",
    }


def test_build_incident_delivery_requested_message_allows_target_flags():
    message = build_incident_delivery_requested_message(
        job_id="job-123",
        incident_id="incident-123",
        deliver_slack=False,
        deliver_ticket=True,
        force_retry=True,
        requested_at="2026-08-22T10:00:00Z",
    )

    assert message["event_type"] == INCIDENT_DELIVERY_REQUESTED
    assert message["deliver_slack"] is False
    assert message["deliver_ticket"] is True
    assert message["force_retry"] is True


def test_incident_delivery_job_type_matches_queue_contract():
    assert JOB_TYPE_INCIDENT_DELIVERY == "incident_delivery"
    assert INCIDENT_DELIVERY_REQUESTED == "incident.delivery.requested"


def test_serialize_queue_message_sorts_keys_and_compacts_json():
    payload = build_incident_delivery_requested_message(
        job_id="job-123",
        incident_id="incident-123",
        requested_at="2026-08-22T10:00:00Z",
    )

    serialized = serialize_queue_message(payload)

    assert serialized == json.dumps(payload, separators=(",", ":"), sort_keys=True)
