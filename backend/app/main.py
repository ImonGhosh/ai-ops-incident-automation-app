from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.errors import register_error_handlers
from app.api.routes.connections import router as connections_router
from app.api.routes.deliveries import router as deliveries_router
from app.api.routes.health import router as health_router
from app.api.routes.incidents import router as incidents_router
from app.api.routes.jobs import router as jobs_router
from app.api.routes.repo_inspection import router as repo_inspection_router
from app.api.routes.repos import router as repos_router
from app.api.routes.runtime import router as runtime_router
from app.api.routes.setup import router as setup_router
from app.core.config import settings
from app.core.runtime_paths import get_runtime_paths
from app.db.init_db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    runtime_paths = get_runtime_paths(settings.runtime_root)
    runtime_paths.ensure_directories()
    init_db()
    app.state.runtime_paths = runtime_paths
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )
    if settings.cors_allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allowed_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(connections_router)
    app.include_router(repos_router)
    app.include_router(repo_inspection_router)
    app.include_router(incidents_router)
    app.include_router(deliveries_router)
    app.include_router(jobs_router)
    app.include_router(runtime_router)
    app.include_router(setup_router)
    return app


app = create_app()
