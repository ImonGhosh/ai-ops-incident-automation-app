from typing import Any, Protocol

from app.core.config import settings
from app.queue.messages import QueuePayload, serialize_queue_message


class SqsClientProtocol(Protocol):
    def send_message(self, **kwargs: Any) -> dict[str, Any]:
        ...


class QueueConfigurationError(RuntimeError):
    pass


class QueueSendError(RuntimeError):
    pass


class SqsQueueClient:
    def __init__(
        self,
        queue_url: str | None = None,
        aws_region: str | None = None,
        endpoint_url: str | None = None,
        client: SqsClientProtocol | None = None,
    ) -> None:
        self.queue_url = queue_url if queue_url is not None else settings.sqs_queue_url
        self.aws_region = aws_region if aws_region is not None else settings.aws_region
        self.endpoint_url = (
            endpoint_url if endpoint_url is not None else settings.sqs_endpoint_url
        )
        self._client = client

    def send_json_message(self, payload: QueuePayload) -> str:
        if not self.queue_url:
            raise QueueConfigurationError("SQS_QUEUE_URL is not configured.")

        try:
            response = self._get_client().send_message(
                QueueUrl=self.queue_url,
                MessageBody=serialize_queue_message(payload),
            )
        except QueueConfigurationError:
            raise
        except Exception as exc:
            raise QueueSendError(f"Failed to send SQS message: {exc}") from exc

        message_id = response.get("MessageId")
        if not message_id:
            raise QueueSendError("SQS send_message response did not include MessageId.")
        return str(message_id)

    def _get_client(self) -> SqsClientProtocol:
        if self._client is not None:
            return self._client

        try:
            import boto3
        except ImportError as exc:
            raise QueueConfigurationError(
                "boto3 is required for SQS. Install backend requirements first."
            ) from exc

        self._client = boto3.client(
            "sqs",
            region_name=self.aws_region,
            endpoint_url=self.endpoint_url,
        )
        return self._client

