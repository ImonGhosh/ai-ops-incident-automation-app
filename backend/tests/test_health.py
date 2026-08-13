from app.api.routes.health import health, ready, version
from app.core.config import settings
from app.core.runtime_paths import get_runtime_paths
from app.db.init_db import init_db


def test_health_returns_alive_status():
    response = health()

    assert response.status == "ok"
    assert response.service == settings.app_name
    assert response.environment == settings.app_env


def test_ready_checks_database_and_runtime_directories():
    get_runtime_paths(settings.runtime_root).ensure_directories()
    init_db()

    response = ready()

    assert response.status == "ready"
    assert response.checks.database == "ok"
    assert response.checks.runtime_directories == "ok"


def test_version_returns_app_metadata():
    response = version()

    assert response.app_name == settings.app_name
    assert response.app_version == settings.app_version
    assert response.environment == settings.app_env
    assert response.api_version == settings.api_version

