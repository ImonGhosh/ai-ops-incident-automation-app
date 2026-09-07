from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.schemas.connections import (
    GitHubConnectionCreate,
    GitHubConnectionResponse,
    LokiConnectionCreate,
    LokiConnectionDefaultsUpdate,
    LokiConnectionResponse,
)
from app.services.connection_service import (
    create_github_connection,
    create_loki_connection,
    get_github_connection,
    get_loki_connection,
    list_github_connections,
    list_loki_connections,
    update_loki_connection_defaults,
)
from app.services.github_validation_service import (
    GitHubValidationError,
    validate_github_connection,
)
from app.services.loki_validation_service import (
    LokiValidationError,
    validate_loki_connection,
)

router = APIRouter(
    prefix=f"/api/{settings.api_version}/connections",
    tags=["connections"],
)


def _not_found(resource_name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "resource_not_found",
            "message": f"{resource_name} was not found.",
        },
    )


@router.post(
    "/github",
    response_model=GitHubConnectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_github_connection_endpoint(
    payload: GitHubConnectionCreate,
    db: Session = Depends(get_db),
) -> GitHubConnectionResponse:
    try:
        validate_github_connection(payload)
    except GitHubValidationError as exc:
        raise _validation_error(exc) from exc
    return create_github_connection(db, payload)


@router.get("/github", response_model=list[GitHubConnectionResponse])
def list_github_connections_endpoint(
    db: Session = Depends(get_db),
) -> list[GitHubConnectionResponse]:
    return list_github_connections(db)


@router.get("/github/{connection_id}", response_model=GitHubConnectionResponse)
def get_github_connection_endpoint(
    connection_id: str,
    db: Session = Depends(get_db),
) -> GitHubConnectionResponse:
    connection = get_github_connection(db, connection_id)
    if connection is None:
        raise _not_found("GitHub connection")
    return connection


@router.post(
    "/loki",
    response_model=LokiConnectionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_loki_connection_endpoint(
    payload: LokiConnectionCreate,
    db: Session = Depends(get_db),
) -> LokiConnectionResponse:
    try:
        validate_loki_connection(payload)
    except LokiValidationError as exc:
        raise _validation_error(exc) from exc
    return create_loki_connection(db, payload)


@router.get("/loki", response_model=list[LokiConnectionResponse])
def list_loki_connections_endpoint(
    db: Session = Depends(get_db),
) -> list[LokiConnectionResponse]:
    return list_loki_connections(db)


@router.get("/loki/{connection_id}", response_model=LokiConnectionResponse)
def get_loki_connection_endpoint(
    connection_id: str,
    db: Session = Depends(get_db),
) -> LokiConnectionResponse:
    connection = get_loki_connection(db, connection_id)
    if connection is None:
        raise _not_found("Loki connection")
    return connection


@router.patch("/loki/{connection_id}/defaults", response_model=LokiConnectionResponse)
def update_loki_connection_defaults_endpoint(
    connection_id: str,
    payload: LokiConnectionDefaultsUpdate,
    db: Session = Depends(get_db),
) -> LokiConnectionResponse:
    connection = get_loki_connection(db, connection_id)
    if connection is None:
        raise _not_found("Loki connection")

    validation_payload = LokiConnectionCreate(
        name=connection.name,
        base_url=connection.base_url,
        default_query=payload.default_query,
        default_detection_mode=payload.default_detection_mode,
        environment=connection.environment,
    )
    try:
        validate_loki_connection(validation_payload)
    except LokiValidationError as exc:
        raise _validation_error(exc) from exc

    return update_loki_connection_defaults(db, connection, payload)


def _validation_error(exc: GitHubValidationError | LokiValidationError) -> HTTPException:
    detail = {
        "code": exc.code,
        "message": exc.message,
    }
    if exc.field is not None:
        detail["fields"] = [
            {
                "loc": ["body", exc.field],
                "message": exc.message,
                "type": exc.code,
            }
        ]

    return HTTPException(
        status_code=exc.http_status_code,
        detail=detail,
    )
