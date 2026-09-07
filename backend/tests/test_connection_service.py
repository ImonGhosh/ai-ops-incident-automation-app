from app.schemas.connections import (
    LokiConnectionCreate,
    LokiConnectionDefaultsUpdate,
)
from app.services.connection_service import (
    create_loki_connection,
    update_loki_connection_defaults,
)


def test_update_loki_connection_defaults_only_changes_query_and_mode(db_session):
    connection = create_loki_connection(
        db_session,
        LokiConnectionCreate(
            name="Local Loki",
            base_url="http://localhost:3100",
            default_query='{service="demo-order-service"}',
            default_detection_mode="query_plus_heuristics",
            environment="local",
        ),
    )

    updated = update_loki_connection_defaults(
        db_session,
        connection,
        LokiConnectionDefaultsUpdate(
            default_query='{service="demo-order-service", environment="local"}',
            default_detection_mode="query_only",
        ),
    )

    assert updated.id == connection.id
    assert updated.name == "Local Loki"
    assert updated.base_url == "http://localhost:3100/"
    assert updated.environment == "local"
    assert updated.default_query == (
        '{service="demo-order-service", environment="local"}'
    )
    assert updated.default_detection_mode == "query_only"
