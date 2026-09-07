from pathlib import Path

from sqlalchemy import inspect, text

from app.core.config import settings
from app.db import models  # noqa: F401
from app.db.base import Base
from app.db.session import engine


def _sqlite_path_from_url(database_url: str) -> Path | None:
    if not database_url.startswith("sqlite:///"):
        return None
    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path == ":memory:":
        return None
    return Path(raw_path)


def init_db() -> None:
    sqlite_path = _sqlite_path_from_url(settings.database_url)
    if sqlite_path is not None:
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_agent_runs_tool_calls_column()
    ensure_sqlite_delivery_records_columns()
    ensure_sqlite_incidents_resolved_at_column()
    ensure_sqlite_log_source_default_detection_mode_column()


def ensure_sqlite_agent_runs_tool_calls_column() -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if "agent_runs" not in inspector.get_table_names():
        return

    column_names = {
        column["name"]
        for column in inspector.get_columns("agent_runs")
    }
    if "tool_calls_json" in column_names:
        return

    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE agent_runs ADD COLUMN tool_calls_json TEXT"))


def ensure_sqlite_delivery_records_columns() -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if "delivery_records" not in inspector.get_table_names():
        return

    column_names = {
        column["name"]
        for column in inspector.get_columns("delivery_records")
    }
    column_definitions = {
        "provider": "ALTER TABLE delivery_records ADD COLUMN provider VARCHAR(50)",
        "idempotency_key": (
            "ALTER TABLE delivery_records ADD COLUMN idempotency_key VARCHAR(300)"
        ),
        "analysis_output_hash": (
            "ALTER TABLE delivery_records ADD COLUMN analysis_output_hash VARCHAR(64)"
        ),
        "attempt_count": (
            "ALTER TABLE delivery_records ADD COLUMN attempt_count INTEGER "
            "NOT NULL DEFAULT 0"
        ),
        "last_attempt_at": (
            "ALTER TABLE delivery_records ADD COLUMN last_attempt_at DATETIME"
        ),
    }

    with engine.begin() as connection:
        for column_name, statement in column_definitions.items():
            if column_name not in column_names:
                connection.execute(text(statement))
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "ix_delivery_records_idempotency_key_unique "
                "ON delivery_records (idempotency_key)"
            )
        )


def ensure_sqlite_incidents_resolved_at_column() -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if "incidents" not in inspector.get_table_names():
        return

    column_names = {
        column["name"]
        for column in inspector.get_columns("incidents")
    }
    if "resolved_at" in column_names:
        return

    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE incidents ADD COLUMN resolved_at DATETIME"))


def ensure_sqlite_log_source_default_detection_mode_column() -> None:
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    if "log_source_connections" not in inspector.get_table_names():
        return

    column_names = {
        column["name"]
        for column in inspector.get_columns("log_source_connections")
    }
    if "default_detection_mode" in column_names:
        return

    with engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE log_source_connections "
                "ADD COLUMN default_detection_mode VARCHAR(50) "
                "NOT NULL DEFAULT 'query_plus_heuristics'"
            )
        )
