import pytest
from fastapi import HTTPException

from app.api.routes import connections as connection_routes
from app.api.routes.connections import (
    create_github_connection_endpoint,
    create_loki_connection_endpoint,
    get_github_connection_endpoint,
    get_loki_connection_endpoint,
    list_github_connections_endpoint,
    list_loki_connections_endpoint,
    update_loki_connection_defaults_endpoint,
)
from app.schemas.connections import (
    GitHubConnectionCreate,
    LokiConnectionCreate,
    LokiConnectionDefaultsUpdate,
)
from app.services.github_validation_service import GitHubValidationError
from app.services.loki_validation_service import LokiValidationError


def test_github_connection_can_be_created_listed_and_retrieved(db_session, monkeypatch):
    monkeypatch.setattr(
        connection_routes,
        "validate_github_connection",
        lambda payload: None,
    )

    created = create_github_connection_endpoint(
        GitHubConnectionCreate(
            name="Demo Order Service",
            owner="local",
            repo="demo_order_service",
        ),
        db=db_session,
    )

    listed = list_github_connections_endpoint(db=db_session)
    retrieved = get_github_connection_endpoint(created.id, db=db_session)

    assert created.provider == "github"
    assert created.connection_status == "configured"
    assert [connection.id for connection in listed] == [created.id]
    assert retrieved.id == created.id


def test_github_create_returns_validation_error(db_session, monkeypatch):
    def fail_validation(payload):
        raise GitHubValidationError(
            code="github_repository_not_found",
            message="GitHub repository was not found or is not accessible.",
            field="repo",
        )

    monkeypatch.setattr(
        connection_routes,
        "validate_github_connection",
        fail_validation,
    )

    with pytest.raises(HTTPException) as error:
        create_github_connection_endpoint(
            GitHubConnectionCreate(
                name="Missing Repo",
                owner="missing",
                repo="missing",
            ),
            db=db_session,
        )

    assert error.value.status_code == 422
    assert error.value.detail == {
        "code": "github_repository_not_found",
        "message": "GitHub repository was not found or is not accessible.",
        "fields": [
            {
                "loc": ["body", "repo"],
                "message": "GitHub repository was not found or is not accessible.",
                "type": "github_repository_not_found",
            }
        ],
    }


def test_loki_connection_can_be_created_listed_and_retrieved(db_session, monkeypatch):
    monkeypatch.setattr(
        connection_routes,
        "validate_loki_connection",
        lambda payload: None,
    )

    created = create_loki_connection_endpoint(
        LokiConnectionCreate(
            name="Local Loki",
            base_url="http://localhost:3100",
            default_query='demo-order-service',
            default_detection_mode="query_only",
            environment="local",
        ),
        db=db_session,
    )

    listed = list_loki_connections_endpoint(db=db_session)
    retrieved = get_loki_connection_endpoint(created.id, db=db_session)

    assert created.provider == "loki"
    assert created.default_detection_mode == "query_only"
    assert created.connection_status == "configured"
    assert [connection.id for connection in listed] == [created.id]
    assert listed[0].default_detection_mode == "query_only"
    assert retrieved.id == created.id
    assert retrieved.default_detection_mode == "query_only"


def test_loki_connection_defaults_to_failure_detection_mode(db_session, monkeypatch):
    monkeypatch.setattr(
        connection_routes,
        "validate_loki_connection",
        lambda payload: None,
    )

    created = create_loki_connection_endpoint(
        LokiConnectionCreate(
            name="Local Loki",
            base_url="http://localhost:3100",
            default_query='{service="demo-order-service"}',
            environment="local",
        ),
        db=db_session,
    )

    assert created.default_detection_mode == "query_plus_heuristics"


def test_loki_connection_defaults_can_be_updated(db_session, monkeypatch):
    validation_payloads = []

    def capture_validation(payload):
        validation_payloads.append(payload)

    monkeypatch.setattr(
        connection_routes,
        "validate_loki_connection",
        capture_validation,
    )

    created = create_loki_connection_endpoint(
        LokiConnectionCreate(
            name="Local Loki",
            base_url="http://localhost:3100",
            default_query='{service="demo-order-service"}',
            default_detection_mode="query_plus_heuristics",
            environment="local",
        ),
        db=db_session,
    )

    updated = update_loki_connection_defaults_endpoint(
        created.id,
        LokiConnectionDefaultsUpdate(
            default_query='{service="demo-order-service", environment="local"}',
            default_detection_mode="query_only",
        ),
        db=db_session,
    )

    assert updated.id == created.id
    assert updated.name == "Local Loki"
    assert updated.base_url == "http://localhost:3100/"
    assert updated.environment == "local"
    assert updated.default_query == (
        '{service="demo-order-service", environment="local"}'
    )
    assert updated.default_detection_mode == "query_only"
    assert len(validation_payloads) == 2
    assert validation_payloads[-1].base_url.unicode_string() == "http://localhost:3100/"
    assert validation_payloads[-1].default_query == (
        '{service="demo-order-service", environment="local"}'
    )


def test_loki_connection_defaults_update_returns_404(db_session, monkeypatch):
    monkeypatch.setattr(
        connection_routes,
        "validate_loki_connection",
        lambda payload: None,
    )

    with pytest.raises(HTTPException) as error:
        update_loki_connection_defaults_endpoint(
            "missing-loki",
            LokiConnectionDefaultsUpdate(
                default_query='{service="demo-order-service"}',
                default_detection_mode="query_only",
            ),
            db=db_session,
        )

    assert error.value.status_code == 404


def test_loki_create_returns_validation_error(db_session, monkeypatch):
    def fail_validation(payload):
        raise LokiValidationError(
            code="loki_query_invalid",
            message="Loki rejected the default LogQL query.",
            field="default_query",
        )

    monkeypatch.setattr(
        connection_routes,
        "validate_loki_connection",
        fail_validation,
    )

    with pytest.raises(HTTPException) as error:
        create_loki_connection_endpoint(
            LokiConnectionCreate(
                name="Bad Loki",
                base_url="http://localhost:3100",
                default_query="bad query",
                environment="local",
            ),
            db=db_session,
        )

    assert error.value.status_code == 422
    assert error.value.detail == {
        "code": "loki_query_invalid",
        "message": "Loki rejected the default LogQL query.",
        "fields": [
            {
                "loc": ["body", "default_query"],
                "message": "Loki rejected the default LogQL query.",
                "type": "loki_query_invalid",
            }
        ],
    }


def test_missing_connections_return_404(db_session):
    with pytest.raises(HTTPException) as github_error:
        get_github_connection_endpoint("missing-github", db=db_session)

    with pytest.raises(HTTPException) as loki_error:
        get_loki_connection_endpoint("missing-loki", db=db_session)

    assert github_error.value.status_code == 404
    assert loki_error.value.status_code == 404
