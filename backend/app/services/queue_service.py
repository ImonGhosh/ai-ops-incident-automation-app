from app.core.config import settings
from app.queue.messages import QueuePayload
from app.queue.sqs_client import SqsQueueClient


class QueueService:
    def __init__(self, queue_client: SqsQueueClient | None = None) -> None:
        self.queue_client = queue_client or SqsQueueClient()

    def send_message(self, payload: QueuePayload) -> str:
        return self.queue_client.send_json_message(payload)


class LocalQueueService:
    def send_message(self, payload: QueuePayload) -> str:
        event_type = str(payload.get("event_type", "unknown"))
        job_id = str(payload.get("job_id", "no-job-id"))
        return f"local-{event_type}-{job_id}"


def get_queue_service() -> QueueService:
    if settings.queue_mode == "local":
        return LocalQueueService()
    return QueueService()
