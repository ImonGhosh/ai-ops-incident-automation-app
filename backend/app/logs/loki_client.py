from __future__ import annotations

from base64 import b64encode
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from socket import timeout as SocketTimeout
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from app.core.config import Settings, settings as default_settings


class LokiClientError(Exception):
    """Base error for Loki query failures."""


class LokiConfigurationError(LokiClientError):
    """Raised when the Loki client is configured with invalid inputs."""


class LokiConnectionError(LokiClientError):
    """Raised when Loki cannot be reached."""


class LokiTimeoutError(LokiConnectionError):
    """Raised when a Loki request times out."""


class LokiHTTPError(LokiClientError):
    """Raised when Loki returns a non-successful HTTP response."""

    def __init__(self, status_code: int, response_body: str) -> None:
        self.status_code = status_code
        self.response_body = response_body
        super().__init__(f"Loki returned HTTP {status_code}.")


class LokiResponseError(LokiClientError):
    """Raised when Loki returns malformed or unsuccessful response data."""


@dataclass(frozen=True)
class LokiLogRecord:
    labels: dict[str, str]
    timestamp_ns: str
    timestamp: datetime
    line: str
    raw_value: list[str]
    raw_stream: dict[str, Any]


def datetime_to_loki_ns(value: datetime) -> str:
    utc_value = _as_utc(value)
    seconds = int(utc_value.timestamp())
    nanoseconds = seconds * 1_000_000_000 + utc_value.microsecond * 1_000
    return str(nanoseconds)


def loki_ns_to_datetime(value: str) -> datetime:
    nanoseconds = int(value)
    seconds, remaining_ns = divmod(nanoseconds, 1_000_000_000)
    return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(
        microsecond=remaining_ns // 1_000
    )


class LokiQueryClient:
    def __init__(self, app_settings: Settings | None = None) -> None:
        self.settings = app_settings or default_settings

    def query_range(
        self,
        *,
        base_url: str,
        query: str,
        start: datetime,
        end: datetime,
        limit: int | None = None,
        direction: str = "BACKWARD",
    ) -> list[LokiLogRecord]:
        normalized_start = _as_utc(start)
        normalized_end = _as_utc(end)
        self.settings.validate_loki_query_window(normalized_start, normalized_end)
        resolved_limit = self.settings.validate_loki_result_limit(limit)

        request = self._build_request(
            base_url=base_url,
            query=query,
            start=normalized_start,
            end=normalized_end,
            limit=resolved_limit,
            direction=direction,
        )

        try:
            with urlopen(request, timeout=self.settings.loki_query_timeout) as response:
                response_body = response.read().decode("utf-8")
        except HTTPError as exc:
            response_body = _read_error_body(exc)
            raise LokiHTTPError(exc.code, response_body) from exc
        except SocketTimeout as exc:
            raise LokiTimeoutError("Loki query timed out.") from exc
        except URLError as exc:
            if isinstance(exc.reason, SocketTimeout):
                raise LokiTimeoutError("Loki query timed out.") from exc
            raise LokiConnectionError(f"Could not connect to Loki: {exc.reason}") from exc

        return parse_query_range_response(response_body)

    def _build_request(
        self,
        *,
        base_url: str,
        query: str,
        start: datetime,
        end: datetime,
        limit: int,
        direction: str,
    ) -> Request:
        endpoint = _query_range_endpoint(base_url)
        params = urlencode(
            {
                "query": query,
                "start": datetime_to_loki_ns(start),
                "end": datetime_to_loki_ns(end),
                "limit": str(limit),
                "direction": direction,
            }
        )
        request = Request(f"{endpoint}?{params}", method="GET")

        username = self.settings.loki_username
        token = self.settings.loki_token
        if bool(username) != bool(token):
            raise LokiConfigurationError(
                "LOKI_USERNAME and LOKI_TOKEN must be configured together."
            )
        if username and token:
            credentials = f"{username}:{token}".encode("utf-8")
            request.add_header(
                "Authorization",
                f"Basic {b64encode(credentials).decode('ascii')}",
            )

        return request


def parse_query_range_response(response_body: str) -> list[LokiLogRecord]:
    try:
        payload = json.loads(response_body)
    except json.JSONDecodeError as exc:
        raise LokiResponseError("Loki returned malformed JSON.") from exc

    if not isinstance(payload, dict):
        raise LokiResponseError("Loki response must be a JSON object.")
    if payload.get("status") != "success":
        raise LokiResponseError("Loki response status was not success.")

    data = payload.get("data")
    if not isinstance(data, dict):
        raise LokiResponseError("Loki response data must be an object.")

    result = data.get("result")
    if not isinstance(result, list):
        raise LokiResponseError("Loki response result must be a list.")

    records: list[LokiLogRecord] = []
    for stream_result in result:
        if not isinstance(stream_result, dict):
            raise LokiResponseError("Loki stream result must be an object.")

        stream = stream_result.get("stream", {})
        if not isinstance(stream, dict):
            raise LokiResponseError("Loki stream labels must be an object.")

        values = stream_result.get("values", [])
        if not isinstance(values, list):
            raise LokiResponseError("Loki stream values must be a list.")

        labels = {str(key): str(value) for key, value in stream.items()}
        for value in values:
            if not isinstance(value, list) or len(value) < 2:
                raise LokiResponseError("Loki log value must be [timestamp, line].")
            timestamp_ns = str(value[0])
            line = str(value[1])
            try:
                timestamp = loki_ns_to_datetime(timestamp_ns)
            except ValueError as exc:
                raise LokiResponseError("Loki log timestamp must be nanoseconds.") from exc

            records.append(
                LokiLogRecord(
                    labels=labels,
                    timestamp_ns=timestamp_ns,
                    timestamp=timestamp,
                    line=line,
                    raw_value=[str(item) for item in value],
                    raw_stream=stream_result,
                )
            )

    return records


def _query_range_endpoint(base_url: str) -> str:
    normalized_base_url = base_url.rstrip("/")
    parsed = urlparse(normalized_base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise LokiConfigurationError("Loki base_url must be an HTTP(S) URL.")
    return f"{normalized_base_url}/loki/api/v1/query_range"


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _read_error_body(error: HTTPError) -> str:
    try:
        return error.read().decode("utf-8")
    except Exception:
        return ""
