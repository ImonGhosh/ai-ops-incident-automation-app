from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import Settings


def test_loki_settings_defaults_are_safe():
    settings = Settings(env_values={})

    assert settings.loki_username is None
    assert settings.loki_token is None
    assert settings.loki_query_timeout_seconds == 10
    assert settings.loki_max_query_window_minutes == 15
    assert settings.loki_default_lookback_minutes == 5
    assert settings.loki_default_limit == 100
    assert settings.loki_max_limit == 1000
    assert settings.incident_evidence_max_records == 100
    assert settings.loki_query_timeout == 10.0
    assert settings.loki_max_query_window == timedelta(minutes=15)
    assert settings.loki_default_lookback == timedelta(minutes=5)


def test_loki_settings_parse_environment_values():
    settings = Settings(
        env_values={
            "LOKI_USERNAME": "123456",
            "LOKI_TOKEN": "secret",
            "LOKI_QUERY_TIMEOUT_SECONDS": "30",
            "LOKI_MAX_QUERY_WINDOW_MINUTES": "60",
            "LOKI_DEFAULT_LOOKBACK_MINUTES": "10",
            "LOKI_DEFAULT_LIMIT": "250",
            "LOKI_MAX_LIMIT": "2000",
            "INCIDENT_EVIDENCE_MAX_RECORDS": "500",
        }
    )

    assert settings.loki_username == "123456"
    assert settings.loki_token == "secret"
    assert settings.loki_query_timeout_seconds == 30
    assert settings.loki_max_query_window_minutes == 60
    assert settings.loki_default_lookback_minutes == 10
    assert settings.loki_default_limit == 250
    assert settings.loki_max_limit == 2000
    assert settings.incident_evidence_max_records == 500


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("LOKI_QUERY_TIMEOUT_SECONDS", "0"),
        ("LOKI_MAX_QUERY_WINDOW_MINUTES", "-1"),
        ("LOKI_DEFAULT_LOOKBACK_MINUTES", "abc"),
        ("LOKI_DEFAULT_LIMIT", "0"),
        ("LOKI_MAX_LIMIT", "-100"),
        ("INCIDENT_EVIDENCE_MAX_RECORDS", "nope"),
    ],
)
def test_loki_settings_reject_invalid_positive_ints(key, value):
    with pytest.raises(ValueError):
        Settings(env_values={key: value})


def test_loki_settings_reject_default_lookback_larger_than_max_window():
    with pytest.raises(ValueError, match="LOKI_DEFAULT_LOOKBACK_MINUTES"):
        Settings(
            env_values={
                "LOKI_DEFAULT_LOOKBACK_MINUTES": "30",
                "LOKI_MAX_QUERY_WINDOW_MINUTES": "15",
            }
        )


def test_loki_settings_reject_default_limit_larger_than_max_limit():
    with pytest.raises(ValueError, match="LOKI_DEFAULT_LIMIT"):
        Settings(
            env_values={
                "LOKI_DEFAULT_LIMIT": "1001",
                "LOKI_MAX_LIMIT": "1000",
            }
        )


def test_validate_loki_query_window_allows_bounded_window():
    settings = Settings(env_values={"LOKI_MAX_QUERY_WINDOW_MINUTES": "15"})
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)
    end = datetime(2026, 8, 6, 10, 15, tzinfo=timezone.utc)

    settings.validate_loki_query_window(start, end)


def test_validate_loki_query_window_rejects_invalid_or_excessive_windows():
    settings = Settings(env_values={"LOKI_MAX_QUERY_WINDOW_MINUTES": "15"})
    start = datetime(2026, 8, 6, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError, match="after start"):
        settings.validate_loki_query_window(start, start)

    with pytest.raises(ValueError, match="exceeds 15 minutes"):
        settings.validate_loki_query_window(start, start + timedelta(minutes=16))


def test_validate_loki_result_limit_defaults_and_rejects_unsafe_limits():
    settings = Settings(
        env_values={
            "LOKI_DEFAULT_LIMIT": "100",
            "LOKI_MAX_LIMIT": "1000",
        }
    )

    assert settings.validate_loki_result_limit() == 100
    assert settings.validate_loki_result_limit(500) == 500

    with pytest.raises(ValueError, match="greater than 0"):
        settings.validate_loki_result_limit(0)

    with pytest.raises(ValueError, match="exceeds 1000"):
        settings.validate_loki_result_limit(1001)
