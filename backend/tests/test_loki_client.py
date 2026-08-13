from datetime import datetime, timedelta, timezone
from io import BytesIO
from socket import timeout as SocketTimeout
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import Settings
from app.logs import loki_client
from app.logs.loki_client import (
    LokiConfigurationError,
    LokiConnectionError,
    LokiHTTPError,
    LokiQueryClient,
    LokiResponseError,
    LokiTimeoutError,
    datetime_to_loki_ns,
    parse_query_range_response,
)


class FakeResponse:
    def __init__(self, body: str) -> None:
        self.body = body.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.body


def test_query_range_builds_request_with_auth_and_query_params(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse(
            """
            {
              "status": "success",
              "data": {
                "resultType": "streams",
                "result": [
                  {
                    "stream": {"service": "demo-order-service"},
                    "values": [["1786010400000000000", "failure happened"]]
                  }
                ]
              }
            }
            """
        )

    monkeypatch.setattr(loki_client, "urlopen", fake_urlopen)
    settings = Settings(
        env_values={
            "LOKI_USERNAME": "123456",
            "LOKI_TOKEN": "secret",
            "LOKI_QUERY_TIMEOUT_SECONDS": "30",
            "LOKI_DEFAULT_LIMIT": "25",
        }
    )
    client = LokiQueryClient(settings)
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 5, tzinfo=timezone.utc)

    records = client.query_range(
        base_url="https://logs-prod-000.grafana.net",
        query='{service="demo-order-service"}',
        start=start,
        end=end,
    )

    request = captured["request"]
    parsed_url = urlparse(request.full_url)
    query_params = parse_qs(parsed_url.query)
    assert parsed_url.scheme == "https"
    assert parsed_url.netloc == "logs-prod-000.grafana.net"
    assert parsed_url.path == "/loki/api/v1/query_range"
    assert query_params["query"] == ['{service="demo-order-service"}']
    assert query_params["start"] == [datetime_to_loki_ns(start)]
    assert query_params["end"] == [datetime_to_loki_ns(end)]
    assert query_params["limit"] == ["25"]
    assert query_params["direction"] == ["BACKWARD"]
    assert request.get_header("Authorization") == "Basic MTIzNDU2OnNlY3JldA=="
    assert captured["timeout"] == 30.0
    assert records[0].line == "failure happened"


def test_query_range_uses_explicit_limit_and_direction(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return FakeResponse('{"status":"success","data":{"result":[]}}')

    monkeypatch.setattr(loki_client, "urlopen", fake_urlopen)
    client = LokiQueryClient(Settings(env_values={}))
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    end = start + timedelta(minutes=1)

    records = client.query_range(
        base_url="https://logs-prod-000.grafana.net/",
        query="{job=\"api\"}",
        start=start,
        end=end,
        limit=5,
        direction="FORWARD",
    )

    query_params = parse_qs(urlparse(captured["request"].full_url).query)
    assert records == []
    assert query_params["limit"] == ["5"]
    assert query_params["direction"] == ["FORWARD"]


def test_query_range_rejects_invalid_base_url():
    client = LokiQueryClient(Settings(env_values={}))
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(LokiConfigurationError, match="base_url"):
        client.query_range(
            base_url="not-a-url",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=1),
        )


def test_query_range_rejects_partial_auth_configuration():
    client = LokiQueryClient(Settings(env_values={"LOKI_USERNAME": "123456"}))
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(LokiConfigurationError, match="configured together"):
        client.query_range(
            base_url="https://logs-prod-000.grafana.net",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=1),
        )


def test_query_range_uses_settings_validation():
    client = LokiQueryClient(
        Settings(
            env_values={
                "LOKI_MAX_QUERY_WINDOW_MINUTES": "5",
                "LOKI_DEFAULT_LIMIT": "10",
                "LOKI_MAX_LIMIT": "10",
            }
        )
    )
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="exceeds 5 minutes"):
        client.query_range(
            base_url="https://logs-prod-000.grafana.net",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=6),
        )

    with pytest.raises(ValueError, match="exceeds 10"):
        client.query_range(
            base_url="https://logs-prod-000.grafana.net",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=1),
            limit=11,
        )


def test_query_range_converts_http_errors(monkeypatch):
    def fake_urlopen(request, timeout):
        raise HTTPError(
            request.full_url,
            401,
            "Unauthorized",
            hdrs=None,
            fp=BytesIO(b"unauthorized"),
        )

    monkeypatch.setattr(loki_client, "urlopen", fake_urlopen)
    client = LokiQueryClient(Settings(env_values={}))
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(LokiHTTPError) as error:
        client.query_range(
            base_url="https://logs-prod-000.grafana.net",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=1),
        )

    assert error.value.status_code == 401
    assert error.value.response_body == "unauthorized"


def test_query_range_converts_timeout_errors(monkeypatch):
    def fake_urlopen(request, timeout):
        raise SocketTimeout("timed out")

    monkeypatch.setattr(loki_client, "urlopen", fake_urlopen)
    client = LokiQueryClient(Settings(env_values={}))
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(LokiTimeoutError):
        client.query_range(
            base_url="https://logs-prod-000.grafana.net",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=1),
        )


def test_query_range_converts_url_errors(monkeypatch):
    def fake_urlopen(request, timeout):
        raise URLError("dns failed")

    monkeypatch.setattr(loki_client, "urlopen", fake_urlopen)
    client = LokiQueryClient(Settings(env_values={}))
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(LokiConnectionError, match="dns failed"):
        client.query_range(
            base_url="https://logs-prod-000.grafana.net",
            query="{job=\"api\"}",
            start=start,
            end=start + timedelta(minutes=1),
        )


def test_parse_query_range_response_returns_raw_records():
    records = parse_query_range_response(
        """
        {
          "status": "success",
          "data": {
            "resultType": "streams",
            "result": [
              {
                "stream": {"app": "orders", "namespace": "prod"},
                "values": [
                  ["1786010400123456000", "first log"],
                  ["1786010401123456000", "second log"]
                ]
              }
            ]
          }
        }
        """
    )

    assert len(records) == 2
    assert records[0].labels == {"app": "orders", "namespace": "prod"}
    assert records[0].timestamp_ns == "1786010400123456000"
    assert records[0].timestamp == datetime(
        2026,
        8,
        6,
        10,
        0,
        0,
        123456,
        tzinfo=timezone.utc,
    )
    assert records[0].line == "first log"
    assert records[0].raw_value == ["1786010400123456000", "first log"]
    assert records[0].raw_stream["stream"]["app"] == "orders"


@pytest.mark.parametrize(
    "response_body",
    [
        "not-json",
        "[]",
        '{"status":"error","error":"bad query"}',
        '{"status":"success"}',
        '{"status":"success","data":{"result":{}}}',
        '{"status":"success","data":{"result":[{"stream":[],"values":[]}]}}',
        '{"status":"success","data":{"result":[{"stream":{},"values":{}}]}}',
        '{"status":"success","data":{"result":[{"stream":{},"values":[["only-one"]]}]}}',
        '{"status":"success","data":{"result":[{"stream":{},"values":[["bad-ts","line"]]}]}}',
    ],
)
def test_parse_query_range_response_rejects_malformed_payloads(response_body):
    with pytest.raises(LokiResponseError):
        parse_query_range_response(response_body)
