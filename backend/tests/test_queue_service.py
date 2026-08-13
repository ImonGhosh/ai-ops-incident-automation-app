from app.services import queue_service


def test_get_queue_service_uses_local_queue_when_local_mode_is_on(monkeypatch):
    monkeypatch.setattr(queue_service.settings, "local_mode", True)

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


def test_get_queue_service_uses_sqs_queue_when_local_mode_is_off(monkeypatch):
    monkeypatch.setattr(queue_service.settings, "local_mode", False)

    service = queue_service.get_queue_service()

    assert isinstance(service, queue_service.QueueService)
