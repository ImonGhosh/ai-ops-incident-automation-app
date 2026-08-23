from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.schemas.deliveries import SlackIncidentPayload, TicketIncidentPayload
from app.services.delivery_service import (
    DELIVERY_STATUS_FAILED,
    DELIVERY_STATUS_SENT,
    DELIVERY_TYPE_SLACK,
    DELIVERY_TYPE_TICKET,
    DeliveryAdapterResult,
    DeliveryConfigurationError,
)


SLACK_API_BASE_URL = "https://slack.com/api"
DEFAULT_SLACK_TIMEOUT_SECONDS = 10.0
SlackHttpPost = Callable[[str, dict[str, Any], str, float], dict[str, Any]]
SlackHttpFormPost = Callable[[str, dict[str, str], str, float], dict[str, Any]]

GITHUB_API_BASE_URL = "https://api.github.com"
DEFAULT_GITHUB_TIMEOUT_SECONDS = 10.0
GitHubHttpPost = Callable[[str, dict[str, Any], str, float], dict[str, Any]]

logger = logging.getLogger(__name__)


def stable_fake_id(*parts: str) -> str:
    raw_value = ":".join(parts)
    return hashlib.sha256(raw_value.encode("utf-8")).hexdigest()[:16]


class FakeSlackDeliveryAdapter:
    provider_name = "fake-slack"

    def send_message(
        self,
        payload: SlackIncidentPayload,
    ) -> DeliveryAdapterResult:
        message_id = stable_fake_id(
            self.provider_name,
            payload.channel_id,
            payload.incident_id,
            payload.text,
        )
        return DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_SLACK,
            status=DELIVERY_STATUS_SENT,
            provider=self.provider_name,
            target=payload.channel_id,
            external_id=f"fake-slack-{message_id}",
            external_url=(
                "https://fake.slack.local/archives/"
                f"{payload.channel_id}/p{message_id}"
            ),
        )


class SlackApiDeliveryAdapter:
    provider_name = "slack"

    def __init__(
        self,
        *,
        bot_token: str,
        default_channel_id: str,
        api_base_url: str = SLACK_API_BASE_URL,
        timeout_seconds: float = DEFAULT_SLACK_TIMEOUT_SECONDS,
        http_post: SlackHttpPost | None = None,
        http_form_post: SlackHttpFormPost | None = None,
    ) -> None:
        if not bot_token.strip():
            raise DeliveryConfigurationError("SLACK_BOT_TOKEN is required.")
        if not default_channel_id.strip():
            raise DeliveryConfigurationError("SLACK_CHANNEL_ID is required.")
        self.bot_token = bot_token
        self.default_channel_id = default_channel_id
        self.api_base_url = api_base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.http_post = http_post or slack_http_post
        self.http_form_post = http_form_post or slack_http_form_post

    @classmethod
    def from_settings(cls, settings: Settings) -> "SlackApiDeliveryAdapter":
        if settings.slack_bot_token is None:
            raise DeliveryConfigurationError("SLACK_BOT_TOKEN is required.")
        if settings.slack_channel_id is None:
            raise DeliveryConfigurationError("SLACK_CHANNEL_ID is required.")
        return cls(
            bot_token=settings.slack_bot_token,
            default_channel_id=settings.slack_channel_id,
        )

    def send_message(
        self,
        payload: SlackIncidentPayload,
    ) -> DeliveryAdapterResult:
        channel_id = payload.channel_id or self.default_channel_id
        try:
            response = self.http_post(
                f"{self.api_base_url}/chat.postMessage",
                build_slack_post_message_body(payload, channel_id),
                self.bot_token,
                self.timeout_seconds,
            )
            if not response.get("ok"):
                return failed_slack_result(
                    target=channel_id,
                    error_message=slack_error_message("chat.postMessage", response),
                )

            slack_channel = str(response.get("channel") or channel_id)
            slack_ts = str(response.get("ts") or "")
            external_id = slack_message_id(slack_channel, slack_ts)
            external_url = self.resolve_permalink(
                channel_id=slack_channel,
                message_ts=slack_ts,
            )

            return DeliveryAdapterResult(
                delivery_type=DELIVERY_TYPE_SLACK,
                status=DELIVERY_STATUS_SENT,
                provider=self.provider_name,
                target=slack_channel,
                external_id=external_id,
                external_url=external_url,
            )
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            return failed_slack_result(
                target=channel_id,
                error_message=f"Slack delivery failed: {exc}",
            )

    def resolve_permalink(
        self,
        *,
        channel_id: str,
        message_ts: str,
    ) -> str | None:
        if not channel_id or not message_ts:
            logger.warning(
                "Skipping Slack permalink lookup because channel_id or message_ts is missing. "
                "channel_id=%s message_ts_present=%s",
                channel_id,
                bool(message_ts),
            )
            return None
        try:
            response = self.http_form_post(
                f"{self.api_base_url}/chat.getPermalink",
                {
                    "channel": channel_id,
                    "message_ts": message_ts,
                },
                self.bot_token,
                self.timeout_seconds,
            )
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            logger.warning(
                "Slack permalink lookup failed after message post. "
                "channel_id=%s message_ts=%s error=%s",
                channel_id,
                message_ts,
                exc,
            )
            return None
        if not response.get("ok"):
            logger.warning(
                "Slack permalink lookup returned an error after message post. "
                "channel_id=%s message_ts=%s response=%s",
                channel_id,
                message_ts,
                redact_slack_response(response),
            )
            return None
        permalink = response.get("permalink")
        if not isinstance(permalink, str) or not permalink:
            logger.warning(
                "Slack permalink lookup returned no permalink after message post. "
                "channel_id=%s message_ts=%s response=%s",
                channel_id,
                message_ts,
                redact_slack_response(response),
            )
            return None
        return permalink


class FakeTicketDeliveryAdapter:
    provider_name = "fake-ticket"

    def create_ticket(
        self,
        payload: TicketIncidentPayload,
    ) -> DeliveryAdapterResult:
        ticket_id = stable_fake_id(
            self.provider_name,
            payload.provider,
            payload.target,
            payload.incident_id,
            payload.title,
        )
        return DeliveryAdapterResult(
            delivery_type=DELIVERY_TYPE_TICKET,
            status=DELIVERY_STATUS_SENT,
            provider=self.provider_name,
            target=payload.target,
            external_id=f"fake-ticket-{ticket_id}",
            external_url=(
                "https://fake.ticket.local/"
                f"{payload.provider}/{payload.target}/tickets/{ticket_id}"
            ),
        )


class GitHubIssuesDeliveryAdapter:
    provider_name = "github"

    def __init__(
        self,
        *,
        api_token: str,
        repository: str,
        api_base_url: str = GITHUB_API_BASE_URL,
        timeout_seconds: float = DEFAULT_GITHUB_TIMEOUT_SECONDS,
        http_post: GitHubHttpPost | None = None,
    ) -> None:
        if not api_token.strip():
            raise DeliveryConfigurationError("TICKET_API_TOKEN is required.")
        owner, repo = parse_github_repository(repository)
        self.api_token = api_token
        self.repository = f"{owner}/{repo}"
        self.owner = owner
        self.repo = repo
        self.api_base_url = api_base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.http_post = http_post or github_http_post

    @classmethod
    def from_settings(cls, settings: Settings) -> "GitHubIssuesDeliveryAdapter":
        if settings.ticket_provider != "github":
            raise DeliveryConfigurationError(
                "GitHubIssuesDeliveryAdapter requires TICKET_PROVIDER=github."
            )
        if settings.ticket_api_token is None:
            raise DeliveryConfigurationError("TICKET_API_TOKEN is required.")
        if settings.ticket_repository is None:
            raise DeliveryConfigurationError("TICKET_REPOSITORY is required.")
        return cls(
            api_token=settings.ticket_api_token,
            repository=settings.ticket_repository,
            api_base_url=settings.ticket_base_url or GITHUB_API_BASE_URL,
        )

    def create_ticket(
        self,
        payload: TicketIncidentPayload,
    ) -> DeliveryAdapterResult:
        if payload.provider != "github":
            return failed_github_result(
                target=payload.target,
                error_message="GitHub ticket adapter requires payload.provider=github.",
            )

        target = payload.target or self.repository
        try:
            owner, repo = parse_github_repository(target)
            response = self.http_post(
                build_github_issue_url(self.api_base_url, owner, repo),
                build_github_issue_payload(payload),
                self.api_token,
                self.timeout_seconds,
            )
            issue_number = response.get("number")
            external_id = (
                f"{owner}/{repo}#{issue_number}"
                if issue_number is not None
                else optional_string(response.get("id"))
            )
            external_url = optional_string(response.get("html_url"))

            return DeliveryAdapterResult(
                delivery_type=DELIVERY_TYPE_TICKET,
                status=DELIVERY_STATUS_SENT,
                provider=self.provider_name,
                target=f"{owner}/{repo}",
                external_id=external_id,
                external_url=external_url,
            )
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            return failed_github_result(
                target=target,
                error_message=f"GitHub issue creation failed: {exc}",
            )


def build_slack_post_message_body(
    payload: SlackIncidentPayload,
    channel_id: str,
) -> dict[str, Any]:
    fields = [
        {
            "type": "mrkdwn",
            "text": f"*Service:*\n{payload.service_name}",
        },
        {
            "type": "mrkdwn",
            "text": f"*Environment:*\n{payload.environment}",
        },
        {
            "type": "mrkdwn",
            "text": f"*Severity:*\n{payload.severity}",
        },
        {
            "type": "mrkdwn",
            "text": f"*Confidence:*\n{payload.confidence:.2f}",
        },
    ]
    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": payload.title[:150],
            },
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": payload.text,
            },
        },
        {
            "type": "section",
            "fields": fields,
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Summary:*\n{payload.summary}",
            },
        },
    ]
    if payload.dashboard_url:
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {
                            "type": "plain_text",
                            "text": "Open incident",
                        },
                        "url": payload.dashboard_url,
                    }
                ],
            }
        )

    return {
        "channel": channel_id,
        "text": payload.text,
        "blocks": blocks,
        "unfurl_links": False,
        "unfurl_media": False,
    }


def slack_message_id(channel_id: str, message_ts: str) -> str | None:
    if not channel_id or not message_ts:
        return None
    return f"{channel_id}:{message_ts}"


def slack_error_message(method: str, response: dict[str, Any]) -> str:
    error = response.get("error")
    if isinstance(error, str) and error:
        return f"Slack {method} failed: {error}"
    return f"Slack {method} failed."


def redact_slack_response(response: dict[str, Any]) -> dict[str, Any]:
    redacted = dict(response)
    for key in ("token", "access_token", "bot_token"):
        if key in redacted:
            redacted[key] = "<redacted>"
    return redacted


def failed_slack_result(
    *,
    target: str,
    error_message: str,
) -> DeliveryAdapterResult:
    return DeliveryAdapterResult(
        delivery_type=DELIVERY_TYPE_SLACK,
        status=DELIVERY_STATUS_FAILED,
        provider=SlackApiDeliveryAdapter.provider_name,
        target=target,
        error_message=error_message,
    )


def slack_http_post(
    url: str,
    payload: dict[str, Any],
    bot_token: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {bot_token}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        raw_body = response.read().decode("utf-8")
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError("Slack API response must be a JSON object.")
    return parsed


def slack_http_form_post(
    url: str,
    payload: dict[str, str],
    bot_token: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    request = Request(
        url,
        data=urlencode(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {bot_token}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        raw_body = response.read().decode("utf-8")
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError("Slack API response must be a JSON object.")
    return parsed


def parse_github_repository(repository: str) -> tuple[str, str]:
    parts = repository.strip().split("/")
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise DeliveryConfigurationError(
            "TICKET_REPOSITORY must use owner/repo format for GitHub Issues."
        )
    return parts[0].strip(), parts[1].strip()


def build_github_issue_url(
    api_base_url: str,
    owner: str,
    repo: str,
) -> str:
    encoded_owner = quote(owner, safe="")
    encoded_repo = quote(repo, safe="")
    return f"{api_base_url.rstrip('/')}/repos/{encoded_owner}/{encoded_repo}/issues"


def build_github_issue_payload(
    payload: TicketIncidentPayload,
) -> dict[str, Any]:
    body = (
        f"{payload.body}\n\n"
        "## Incident Metadata\n\n"
        f"- Incident ID: `{payload.incident_id}`\n"
        f"- Service: `{payload.service_name}`\n"
        f"- Environment: `{payload.environment}`\n"
        f"- Severity: `{payload.severity}`\n"
        f"- Confidence: `{payload.confidence:.2f}`\n"
    )
    if payload.dashboard_url:
        body += f"- Dashboard: {payload.dashboard_url}\n"
    return {
        "title": payload.title,
        "body": body,
        "labels": payload.labels,
    }


def failed_github_result(
    *,
    target: str,
    error_message: str,
) -> DeliveryAdapterResult:
    return DeliveryAdapterResult(
        delivery_type=DELIVERY_TYPE_TICKET,
        status=DELIVERY_STATUS_FAILED,
        provider=GitHubIssuesDeliveryAdapter.provider_name,
        target=target,
        error_message=error_message,
    )


def optional_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


def github_http_post(
    url: str,
    payload: dict[str, Any],
    api_token: str,
    timeout_seconds: float,
) -> dict[str, Any]:
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {api_token}",
            "Content-Type": "application/json",
            "User-Agent": "ai-ops-incident-automation",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    with urlopen(request, timeout=timeout_seconds) as response:
        raw_body = response.read().decode("utf-8")
    parsed = json.loads(raw_body)
    if not isinstance(parsed, dict):
        raise ValueError("GitHub API response must be a JSON object.")
    return parsed
