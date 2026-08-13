from fastapi import APIRouter, HTTPException

from app.core.config import settings
from app.core.runtime_paths import get_runtime_paths
from app.db.session import check_database_connection
from app.schemas.common import HealthResponse, ReadinessResponse, VersionResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
    )


@router.get("/ready", response_model=ReadinessResponse)
def ready() -> ReadinessResponse:
    runtime_paths = get_runtime_paths(settings.runtime_root)
    missing_directories = [
        str(path) for path in runtime_paths.required_directories if not path.exists()
    ]

    errors: list[str] = []
    if missing_directories:
        errors.append(f"missing runtime directories: {', '.join(missing_directories)}")

    try:
        check_database_connection()
    except Exception as exc:
        errors.append(f"database unavailable: {exc}")

    if errors:
        raise HTTPException(
            status_code=503,
            detail={
                "status": "not_ready",
                "errors": errors,
            },
        )

    return ReadinessResponse(
        status="ready",
        service=settings.app_name,
        environment=settings.app_env,
        checks={
            "database": "ok",
            "runtime_directories": "ok",
        },
    )


@router.get("/version", response_model=VersionResponse)
def version() -> VersionResponse:
    return VersionResponse(
        app_name=settings.app_name,
        app_version=settings.app_version,
        environment=settings.app_env,
        api_version=settings.api_version,
    )
