import logging
from urllib.error import URLError

import pytest

from app.core.config import Settings
from app.schemas.deliveries import SlackIncidentPayload
from app.services.delivery_adapters import (
    SlackApiDeliveryAdapter,
    build_slack_post_message_body,
    slack_error_message,
    slack_message_id,
)
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_SENT,
    DELIVERY_TYPE_SLACK,
    DeliveryConfigurationError,
    SlackDeliveryAdapter,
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
        dashboard_url="http://127.0.0.1:3000/incidents/incident-123",
    )


def test_slack_api_adapter_requires_token_and_channel():
    with pytest.raises(DeliveryConfigurationError, match="SLACK_BOT_TOKEN"):
        SlackApiDeliveryAdapter(bot_token="", default_channel_id="C123456")

    with pytest.raises(DeliveryConfigurationError, match="SLACK_CHANNEL_ID"):
        SlackApiDeliveryAdapter(bot_token="xoxb-secret", default_channel_id="")


def test_slack_api_adapter_can_be_created_from_settings():
    adapter = SlackApiDeliveryAdapter.from_settings(
        Settings(
            env_values={
                "SLACK_BOT_TOKEN": "xoxb-secret",
                "SLACK_CHANNEL_ID": "C123456",
            }
        )
    )

    assert adapter.bot_token == "xoxb-secret"
    assert adapter.default_channel_id == "C123456"


def test_slack_api_adapter_from_settings_requires_slack_values():
    with pytest.raises(DeliveryConfigurationError, match="SLACK_BOT_TOKEN"):
        SlackApiDeliveryAdapter.from_settings(Settings(env_values={}))

    with pytest.raises(DeliveryConfigurationError, match="SLACK_CHANNEL_ID"):
        SlackApiDeliveryAdapter.from_settings(
            Settings(env_values={"SLACK_BOT_TOKEN": "xoxb-secret"})
        )


def test_slack_api_adapter_posts_message_and_resolves_permalink():
    json_calls = []
    form_calls = []

    def fake_http_post(url, payload, bot_token, timeout_seconds):
        json_calls.append((url, payload, bot_token, timeout_seconds))
        if url.endswith("/chat.postMessage"):
            return {
                "ok": True,
                "channel": "C123456",
                "ts": "1692440000.123456",
            }
        raise AssertionError(f"Unexpected Slack URL: {url}")

    def fake_http_form_post(url, payload, bot_token, timeout_seconds):
        form_calls.append((url, payload, bot_token, timeout_seconds))
        if url.endswith("/chat.getPermalink"):
            return {
                "ok": True,
                "permalink": (
                    "https://example.slack.com/archives/C123456/"
                    "p1692440000123456"
                ),
            }
        raise AssertionError(f"Unexpected Slack URL: {url}")

    adapter = SlackApiDeliveryAdapter(
        bot_token="xoxb-secret",
        default_channel_id="C123456",
        http_post=fake_http_post,
        http_form_post=fake_http_form_post,
    )
    payload = build_slack_payload()

    result = adapter.send_message(payload)

    assert isinstance(adapter, SlackDeliveryAdapter)
    assert result.delivery_type == DELIVERY_TYPE_SLACK
    assert result.status == DELIVERY_STATUS_SENT
    assert result.provider == "slack"
    assert result.target == "C123456"
    assert result.external_id == "C123456:1692440000.123456"
    assert result.external_url == (
        "https://example.slack.com/archives/C123456/p1692440000123456"
    )
    assert len(json_calls) == 1
    assert len(form_calls) == 1
    assert json_calls[0][0].endswith("/chat.postMessage")
    assert json_calls[0][1]["channel"] == "C123456"
    assert json_calls[0][1]["text"] == payload.text
    assert json_calls[0][2] == "xoxb-secret"
    assert form_calls[0][0].endswith("/chat.getPermalink")
    assert form_calls[0][1] == {
        "channel": "C123456",
        "message_ts": "1692440000.123456",
    }


def test_slack_api_adapter_returns_failed_result_when_post_message_fails():
    def fake_http_post(url, payload, bot_token, timeout_seconds):
        assert url.endswith("/chat.postMessage")
        return {"ok": False, "error": "not_in_channel"}

    adapter = SlackApiDeliveryAdapter(
        bot_token="xoxb-secret",
        default_channel_id="C123456",
        http_post=fake_http_post,
    )

    result = adapter.send_message(build_slack_payload())

    assert result.status == DELIVERY_STATUS_FAILED
    assert result.provider == "slack"
    assert result.target == "C123456"
    assert result.error_message == "Slack chat.postMessage failed: not_in_channel"


def test_slack_api_adapter_keeps_sent_status_when_permalink_lookup_fails(caplog):
    def fake_http_post(url, payload, bot_token, timeout_seconds):
        assert url.endswith("/chat.postMessage")
        return {
            "ok": True,
            "channel": "C123456",
            "ts": "1692440000.123456",
        }

    def fake_http_form_post(url, payload, bot_token, timeout_seconds):
        assert url.endswith("/chat.getPermalink")
        assert payload == {
            "channel": "C123456",
            "message_ts": "1692440000.123456",
        }
        raise URLError("temporary permalink failure")

    adapter = SlackApiDeliveryAdapter(
        bot_token="xoxb-secret",
        default_channel_id="C123456",
        http_post=fake_http_post,
        http_form_post=fake_http_form_post,
    )

    caplog.set_level(logging.WARNING)
    result = adapter.send_message(build_slack_payload())

    assert result.status == DELIVERY_STATUS_SENT
    assert result.external_id == "C123456:1692440000.123456"
    assert result.external_url is None
    assert "Slack permalink lookup failed after message post" in caplog.text
    assert "temporary permalink failure" in caplog.text


def test_slack_api_adapter_logs_permalink_api_error(caplog):
    def fake_http_post(url, payload, bot_token, timeout_seconds):
        if url.endswith("/chat.postMessage"):
            return {
                "ok": True,
                "channel": "C123456",
                "ts": "1692440000.123456",
            }
        raise AssertionError(f"Unexpected Slack URL: {url}")

    def fake_http_form_post(url, payload, bot_token, timeout_seconds):
        assert url.endswith("/chat.getPermalink")
        assert payload == {
            "channel": "C123456",
            "message_ts": "1692440000.123456",
        }
        return {"ok": False, "error": "channel_not_found"}

    adapter = SlackApiDeliveryAdapter(
        bot_token="xoxb-secret",
        default_channel_id="C123456",
        http_post=fake_http_post,
        http_form_post=fake_http_form_post,
    )

    caplog.set_level(logging.WARNING)
    result = adapter.send_message(build_slack_payload())

    assert result.status == DELIVERY_STATUS_SENT
    assert result.external_url is None
    assert "Slack permalink lookup returned an error after message post" in caplog.text
    assert "channel_not_found" in caplog.text


def test_slack_api_adapter_returns_failed_result_for_transport_error():
    def fake_http_post(url, payload, bot_token, timeout_seconds):
        raise URLError("network unavailable")

    adapter = SlackApiDeliveryAdapter(
        bot_token="xoxb-secret",
        default_channel_id="C123456",
        http_post=fake_http_post,
    )

    result = adapter.send_message(build_slack_payload())

    assert result.status == DELIVERY_STATUS_FAILED
    assert result.error_message is not None
    assert "network unavailable" in result.error_message


def test_build_slack_post_message_body_includes_incident_summary_and_button():
    payload = build_slack_payload()

    body = build_slack_post_message_body(payload, payload.channel_id)

    assert body["channel"] == payload.channel_id
    assert body["text"] == payload.text
    assert body["unfurl_links"] is False
    assert body["unfurl_media"] is False
    assert body["blocks"][0]["type"] == "header"
    assert body["blocks"][1]["text"]["text"] == payload.text
    assert body["blocks"][-1]["type"] == "actions"
    assert body["blocks"][-1]["elements"][0]["url"] == payload.dashboard_url


def test_slack_message_id_and_error_message_helpers():
    assert slack_message_id("C123456", "1692440000.123456") == (
        "C123456:1692440000.123456"
    )
    assert slack_message_id("", "1692440000.123456") is None
    assert slack_error_message("chat.postMessage", {"ok": False}) == (
        "Slack chat.postMessage failed."
    )
