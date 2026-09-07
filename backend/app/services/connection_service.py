from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LogSourceConnection, RepositoryConnection
from app.schemas.connections import (
    GitHubConnectionCreate,
    LokiConnectionCreate,
    LokiConnectionDefaultsUpdate,
)


def create_github_connection(
    db: Session,
    payload: GitHubConnectionCreate,
) -> RepositoryConnection:
    connection = RepositoryConnection(
        name=payload.name,
        owner=payload.owner,
        repo=payload.repo,
        default_branch=payload.default_branch,
    )
    db.add(connection)
    db.commit()
    db.refresh(connection)
    return connection


def list_github_connections(db: Session) -> list[RepositoryConnection]:
    statement = select(RepositoryConnection).order_by(
        RepositoryConnection.created_at.desc()
    )
    return list(db.scalars(statement).all())


def get_github_connection(
    db: Session,
    connection_id: str,
) -> RepositoryConnection | None:
    return db.get(RepositoryConnection, connection_id)


def create_loki_connection(
    db: Session,
    payload: LokiConnectionCreate,
) -> LogSourceConnection:
    connection = LogSourceConnection(
        name=payload.name,
        base_url=str(payload.base_url),
        default_query=payload.default_query,
        default_detection_mode=payload.default_detection_mode,
        environment=payload.environment,
    )
    db.add(connection)
    db.commit()
    db.refresh(connection)
    return connection


def list_loki_connections(db: Session) -> list[LogSourceConnection]:
    statement = select(LogSourceConnection).order_by(LogSourceConnection.created_at.desc())
    return list(db.scalars(statement).all())


def get_loki_connection(
    db: Session,
    connection_id: str,
) -> LogSourceConnection | None:
    return db.get(LogSourceConnection, connection_id)


def update_loki_connection_defaults(
    db: Session,
    connection: LogSourceConnection,
    payload: LokiConnectionDefaultsUpdate,
) -> LogSourceConnection:
    connection.default_query = payload.default_query
    connection.default_detection_mode = payload.default_detection_mode
    db.add(connection)
    db.commit()
    db.refresh(connection)
    return connection
