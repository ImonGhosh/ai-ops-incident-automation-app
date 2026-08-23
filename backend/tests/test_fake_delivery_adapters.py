from app.schemas.deliveries import SlackIncidentPayload, TicketIncidentPayload
from app.services.delivery_adapters import (
    FakeSlackDeliveryAdapter,
    FakeTicketDeliveryAdapter,
    stable_fake_id,
)
from app.services.delivery_service import (
    DELIVERY_STATUS_SENT,
    DELIVERY_TYPE_SLACK,
    DELIVERY_TYPE_TICKET,
    SlackDeliveryAdapter,
    TicketDeliveryAdapter,
)


def build_slack_payload() -> SlackIncidentPayload:
    return SlackIncidentPayload(
        incident_id="incident-123",
        channel_id="C123456",
        text="demo-order-service raised a high-severity RuntimeError.",
        title="demo-order-service: RuntimeError",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        confidence=0.82,
        summary="The demo service raised a runtime exception.",
    )


def build_ticket_payload() -> TicketIncidentPayload:
    return TicketIncidentPayload(
        incident_id="incident-123",
        provider="github",
        target="owner/repo",
        title="demo-order-service RuntimeError",
        body="Investigate the controlled runtime exception route.",
        service_name="demo-order-service",
        environment="local",
        severity="high",
        confidence=0.82,
        labels=["incident", "severity-high"],
    )


def test_stable_fake_id_is_deterministic_and_short():
    first = stable_fake_id("fake", "incident-123", "slack")
    second = stable_fake_id("fake", "incident-123", "slack")

    assert first == second
    assert len(first) == 16


def test_fake_slack_adapter_implements_protocol_and_returns_sent_result():
    adapter = FakeSlackDeliveryAdapter()
    payload = build_slack_payload()

    result = adapter.send_message(payload)

    assert isinstance(adapter, SlackDeliveryAdapter)
    assert result.delivery_type == DELIVERY_TYPE_SLACK
    assert result.status == DELIVERY_STATUS_SENT
    assert result.provider == "fake-slack"
    assert result.target == payload.channel_id
    assert result.external_id is not None
    assert result.external_id.startswith("fake-slack-")
    assert result.external_url == (
        "https://fake.slack.local/archives/"
        f"{payload.channel_id}/p{result.external_id.removeprefix('fake-slack-')}"
    )
    assert result.error_message is None


def test_fake_slack_adapter_returns_same_result_for_same_payload():
    adapter = FakeSlackDeliveryAdapter()
    payload = build_slack_payload()

    first = adapter.send_message(payload)
    second = adapter.send_message(payload)

    assert first == second


def test_fake_ticket_adapter_implements_protocol_and_returns_sent_result():
    adapter = FakeTicketDeliveryAdapter()
    payload = build_ticket_payload()

    result = adapter.create_ticket(payload)

    assert isinstance(adapter, TicketDeliveryAdapter)
    assert result.delivery_type == DELIVERY_TYPE_TICKET
    assert result.status == DELIVERY_STATUS_SENT
    assert result.provider == "fake-ticket"
    assert result.target == payload.target
    assert result.external_id is not None
    assert result.external_id.startswith("fake-ticket-")
    assert result.external_url == (
        "https://fake.ticket.local/"
        f"{payload.provider}/{payload.target}/tickets/"
        f"{result.external_id.removeprefix('fake-ticket-')}"
    )
    assert result.error_message is None


def test_fake_ticket_adapter_returns_same_result_for_same_payload():
    adapter = FakeTicketDeliveryAdapter()
    payload = build_ticket_payload()

    first = adapter.create_ticket(payload)
    second = adapter.create_ticket(payload)

    assert first == second
