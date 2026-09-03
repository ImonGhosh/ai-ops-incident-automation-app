from datetime import datetime, timezone

import pytest

from app.logs.loki_client import (
    LokiConfigurationError,
    LokiConnectionError,
    LokiHTTPError,
    LokiResponseError,
    LokiTimeoutError,
)
from app.schemas.connections import LokiConnectionCreate
from app.services.loki_validation_service import (
    LokiValidationError,
    map_loki_http_error,
    validate_loki_connection,
)


class FakeLokiClient:
    def __init__(self, exc: Exception | None = None) -> None:
        self.exc = exc
        self.calls = []

    def query_range(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return []


def build_payload(query: str = '{service_name="demo-order-service"}') -> LokiConnectionCreate:
    return LokiConnectionCreate(
        name="Grafana Cloud Loki",
        base_url="https://logs-prod-000.grafana.net",
        default_query=query,
        environment="development",
    )


def test_validate_loki_connection_runs_bounded_query():
    client = FakeLokiClient()
    now = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)

    validate_loki_connection(build_payload(), loki_client=client, now=now)

    assert client.calls == [
        {
            "base_url": "https://logs-prod-000.grafana.net/",
            "query": '{service_name="demo-order-service"}',
            "start": datetime(2026, 9, 1, 11, 59, tzinfo=timezone.utc),
            "end": now,
            "limit": 1,
        }
    ]


def test_validate_loki_connection_rejects_invalid_query():
    client = FakeLokiClient(LokiHTTPError(400, "parse error"))

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload("bad query"), loki_client=client)

    assert error.value.code == "loki_query_invalid"
    assert error.value.field == "default_query"


def test_validate_loki_connection_rejects_denied_access():
    client = FakeLokiClient(LokiHTTPError(401, "unauthorized"))

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload(), loki_client=client)

    assert error.value.code == "loki_access_denied"
    assert error.value.field == "base_url"


def test_validate_loki_connection_rejects_missing_endpoint():
    client = FakeLokiClient(LokiHTTPError(404, "not found"))

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload(), loki_client=client)

    assert error.value.code == "loki_endpoint_not_found"
    assert error.value.field == "base_url"


def test_validate_loki_connection_reports_backend_credential_misconfiguration():
    client = FakeLokiClient(
        LokiConfigurationError("LOKI_USERNAME and LOKI_TOKEN must be configured together.")
    )

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload(), loki_client=client)

    assert error.value.code == "loki_credentials_misconfigured"
    assert error.value.field is None
    assert error.value.http_status_code == 503


def test_validate_loki_connection_reports_timeout():
    client = FakeLokiClient(LokiTimeoutError("Loki query timed out."))

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload(), loki_client=client)

    assert error.value.code == "loki_validation_timeout"
    assert error.value.field == "base_url"
    assert error.value.http_status_code == 503


def test_validate_loki_connection_reports_connection_failure():
    client = FakeLokiClient(LokiConnectionError("Could not connect to Loki."))

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload(), loki_client=client)

    assert error.value.code == "loki_endpoint_unreachable"
    assert error.value.field == "base_url"
    assert error.value.http_status_code == 503


def test_validate_loki_connection_reports_malformed_response():
    client = FakeLokiClient(LokiResponseError("Loki response status was not success."))

    with pytest.raises(LokiValidationError) as error:
        validate_loki_connection(build_payload(), loki_client=client)

    assert error.value.code == "loki_validation_failed"
    assert error.value.field == "default_query"


def test_map_loki_http_error_handles_rate_limit_as_unavailable():
    error = map_loki_http_error(LokiHTTPError(429, "too many requests"))

    assert error.code == "loki_rate_limited"
    assert error.http_status_code == 503
