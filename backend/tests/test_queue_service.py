from app.services import queue_service


def test_get_queue_service_uses_local_queue_when_queue_mode_is_local(monkeypatch):
    monkeypatch.setattr(queue_service.settings, "queue_mode", "local")

    service = queue_service.get_queue_service()
    message_id = service.send_message(
        {
            "event_type": "repo.sync.requested",
            "job_id": "job-123",
            "repository_connection_id": "repo-123",
        }
    )

    assert isinstance(service, queue_service.LocalQueueService)
    assert message_id == "local-repo.sync.requested-job-123"


def test_local_queue_service_builds_incident_delivery_message_id():
    service = queue_service.LocalQueueService()

    message_id = service.send_message(
        {
            "event_type": "incident.delivery.requested",
            "job_id": "job-123",
            "incident_id": "incident-123",
        }
    )

    assert message_id == "local-incident.delivery.requested-job-123"


def test_get_queue_service_uses_sqs_queue_when_queue_mode_is_sqs(monkeypatch):
    monkeypatch.setattr(queue_service.settings, "queue_mode", "sqs")

    service = queue_service.get_queue_service()

    assert isinstance(service, queue_service.QueueService)
