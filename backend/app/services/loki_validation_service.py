from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

from app.core.config import settings
from app.logs.loki_client import (
    LokiClientError,
    LokiConfigurationError,
    LokiConnectionError,
    LokiHTTPError,
    LokiQueryClient,
    LokiTimeoutError,
)
from app.schemas.connections import LokiConnectionCreate


class LokiValidationClient(Protocol):
    def query_range(
        self,
        *,
        base_url: str,
        query: str,
        start: datetime,
        end: datetime,
        limit: int | None = None,
        direction: str = "BACKWARD",
    ) -> object:
        ...


@dataclass(frozen=True)
class LokiValidationError(Exception):
    code: str
    message: str
    field: str | None = None
    http_status_code: int = 422


def validate_loki_connection(
    payload: LokiConnectionCreate,
    *,
    loki_client: LokiValidationClient | None = None,
    now: datetime | None = None,
) -> None:
    client = loki_client or LokiQueryClient(settings)
    validation_end = now or datetime.now(timezone.utc)
    validation_start = validation_end - timedelta(minutes=1)

    try:
        client.query_range(
            base_url=str(payload.base_url),
            query=payload.default_query,
            start=validation_start,
            end=validation_end,
            limit=1,
        )
    except LokiHTTPError as exc:
        raise map_loki_http_error(exc) from exc
    except LokiConfigurationError as exc:
        raise LokiValidationError(
            code="loki_credentials_misconfigured",
            message=str(exc),
            http_status_code=503,
        ) from exc
    except LokiTimeoutError as exc:
        raise LokiValidationError(
            code="loki_validation_timeout",
            message="Loki validation timed out. Check the endpoint and try again.",
            field="base_url",
            http_status_code=503,
        ) from exc
    except LokiConnectionError as exc:
        raise LokiValidationError(
            code="loki_endpoint_unreachable",
            message="Loki endpoint could not be reached.",
            field="base_url",
            http_status_code=503,
        ) from exc
    except LokiClientError as exc:
        raise LokiValidationError(
            code="loki_validation_failed",
            message="Loki validation failed. Check the endpoint and default query.",
            field="default_query",
        ) from exc
    except ValueError as exc:
        raise LokiValidationError(
            code="loki_validation_failed",
            message=str(exc),
            field="default_query",
        ) from exc


def map_loki_http_error(exc: LokiHTTPError) -> LokiValidationError:
    if exc.status_code == 400:
        return LokiValidationError(
            code="loki_query_invalid",
            message="Loki rejected the default LogQL query.",
            field="default_query",
        )
    if exc.status_code in {401, 403}:
        return LokiValidationError(
            code="loki_access_denied",
            message=(
                "Loki rejected validation. Check backend Loki credentials and "
                "source access."
            ),
            field="base_url",
        )
    if exc.status_code == 404:
        return LokiValidationError(
            code="loki_endpoint_not_found",
            message="Loki query endpoint was not found. Check the base URL.",
            field="base_url",
        )
    if exc.status_code == 429:
        return LokiValidationError(
            code="loki_rate_limited",
            message="Loki validation was rate limited. Try again later.",
            http_status_code=503,
        )

    return LokiValidationError(
        code="loki_validation_unavailable",
        message="Loki validation returned an unexpected response.",
        http_status_code=503,
    )
