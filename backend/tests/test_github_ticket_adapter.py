from urllib.error import URLError

import pytest

from app.core.config import Settings
from app.schemas.deliveries import TicketIncidentPayload
from app.services.delivery_adapters import (
    GITHUB_API_BASE_URL,
    GitHubIssuesDeliveryAdapter,
    build_github_issue_payload,
    build_github_issue_url,
    parse_github_repository,
)
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_SENT,
    DELIVERY_TYPE_TICKET,
    DeliveryConfigurationError,
    TicketDeliveryAdapter,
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
        dashboard_url="http://127.0.0.1:3000/incidents/incident-123",
    )


def test_github_issues_adapter_requires_token_and_repository():
    with pytest.raises(DeliveryConfigurationError, match="TICKET_API_TOKEN"):
        GitHubIssuesDeliveryAdapter(api_token="", repository="owner/repo")

    with pytest.raises(DeliveryConfigurationError, match="owner/repo"):
        GitHubIssuesDeliveryAdapter(api_token="github_pat_secret", repository="")

    with pytest.raises(DeliveryConfigurationError, match="owner/repo"):
        GitHubIssuesDeliveryAdapter(
            api_token="github_pat_secret",
            repository="owner/repo/extra",
        )


def test_github_issues_adapter_can_be_created_from_settings():
    adapter = GitHubIssuesDeliveryAdapter.from_settings(
        Settings(
            env_values={
                "TICKET_PROVIDER": "github",
                "TICKET_API_TOKEN": "github_pat_secret",
                "TICKET_REPOSITORY": "owner/repo",
            }
        )
    )

    assert adapter.api_token == "github_pat_secret"
    assert adapter.repository == "owner/repo"
    assert adapter.api_base_url == GITHUB_API_BASE_URL


def test_github_issues_adapter_from_settings_uses_custom_base_url():
    adapter = GitHubIssuesDeliveryAdapter.from_settings(
        Settings(
            env_values={
                "TICKET_PROVIDER": "github",
                "TICKET_API_TOKEN": "github_pat_secret",
                "TICKET_REPOSITORY": "owner/repo",
                "TICKET_BASE_URL": "https://github-enterprise.example/api/v3",
            }
        )
    )

    assert adapter.api_base_url == "https://github-enterprise.example/api/v3"


def test_github_issues_adapter_from_settings_requires_github_provider():
    with pytest.raises(DeliveryConfigurationError, match="TICKET_PROVIDER=github"):
        GitHubIssuesDeliveryAdapter.from_settings(
            Settings(
                env_values={
                    "TICKET_PROVIDER": "jira",
                    "TICKET_API_TOKEN": "ticket-secret",
                    "TICKET_REPOSITORY": "owner/repo",
                }
            )
        )


def test_github_issues_adapter_from_settings_requires_ticket_values():
    with pytest.raises(DeliveryConfigurationError, match="TICKET_API_TOKEN"):
        GitHubIssuesDeliveryAdapter.from_settings(
            Settings(
                env_values={
                    "TICKET_PROVIDER": "github",
                    "TICKET_REPOSITORY": "owner/repo",
                }
            )
        )

    with pytest.raises(DeliveryConfigurationError, match="TICKET_REPOSITORY"):
        GitHubIssuesDeliveryAdapter.from_settings(
            Settings(
                env_values={
                    "TICKET_PROVIDER": "github",
                    "TICKET_API_TOKEN": "github_pat_secret",
                }
            )
        )


def test_github_issues_adapter_creates_issue_and_returns_issue_metadata():
    calls = []

    def fake_http_post(url, payload, api_token, timeout_seconds):
        calls.append((url, payload, api_token, timeout_seconds))
        return {
            "id": 1001,
            "number": 42,
            "html_url": "https://github.com/owner/repo/issues/42",
        }

    adapter = GitHubIssuesDeliveryAdapter(
        api_token="github_pat_secret",
        repository="owner/repo",
        http_post=fake_http_post,
    )
    payload = build_ticket_payload()

    result = adapter.create_ticket(payload)

    assert isinstance(adapter, TicketDeliveryAdapter)
    assert result.delivery_type == DELIVERY_TYPE_TICKET
    assert result.status == DELIVERY_STATUS_SENT
    assert result.provider == "github"
    assert result.target == "owner/repo"
    assert result.external_id == "owner/repo#42"
    assert result.external_url == "https://github.com/owner/repo/issues/42"
    assert len(calls) == 1
    assert calls[0][0] == "https://api.github.com/repos/owner/repo/issues"
    assert calls[0][1]["title"] == payload.title
    assert "Incident ID: `incident-123`" in calls[0][1]["body"]
    assert calls[0][1]["labels"] == ["incident", "severity-high"]
    assert calls[0][2] == "github_pat_secret"


def test_github_issues_adapter_returns_failed_result_for_wrong_payload_provider():
    adapter = GitHubIssuesDeliveryAdapter(
        api_token="github_pat_secret",
        repository="owner/repo",
    )
    payload = build_ticket_payload().model_copy(update={"provider": "jira"})

    result = adapter.create_ticket(payload)

    assert result.status == DELIVERY_STATUS_FAILED
    assert result.provider == "github"
    assert result.error_message == (
        "GitHub ticket adapter requires payload.provider=github."
    )


def test_github_issues_adapter_returns_failed_result_for_transport_error():
    def fake_http_post(url, payload, api_token, timeout_seconds):
        raise URLError("network unavailable")

    adapter = GitHubIssuesDeliveryAdapter(
        api_token="github_pat_secret",
        repository="owner/repo",
        http_post=fake_http_post,
    )

    result = adapter.create_ticket(build_ticket_payload())

    assert result.status == DELIVERY_STATUS_FAILED
    assert result.error_message is not None
    assert "network unavailable" in result.error_message


def test_github_issues_adapter_returns_response_id_when_number_is_missing():
    def fake_http_post(url, payload, api_token, timeout_seconds):
        return {
            "id": 1001,
            "html_url": "https://github.com/owner/repo/issues/42",
        }

    adapter = GitHubIssuesDeliveryAdapter(
        api_token="github_pat_secret",
        repository="owner/repo",
        http_post=fake_http_post,
    )

    result = adapter.create_ticket(build_ticket_payload())

    assert result.status == DELIVERY_STATUS_SENT
    assert result.external_id == "1001"


def test_github_issue_helpers_validate_and_build_payloads():
    assert parse_github_repository(" owner/repo ") == ("owner", "repo")
    assert build_github_issue_url(
        "https://api.github.com/",
        "owner name",
        "repo/name",
    ) == "https://api.github.com/repos/owner%20name/repo%2Fname/issues"

    payload = build_github_issue_payload(build_ticket_payload())

    assert payload["title"] == "demo-order-service RuntimeError"
    assert payload["labels"] == ["incident", "severity-high"]
    assert "Investigate the controlled runtime exception route." in payload["body"]
    assert "- Severity: `high`" in payload["body"]
    assert "- Confidence: `0.82`" in payload["body"]
    assert "http://127.0.0.1:3000/incidents/incident-123" in payload["body"]
