from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.db.session import get_db
from app.schemas.setup import SetupStatusResponse
from app.services.setup_status_service import build_setup_status

router = APIRouter(
    prefix=f"/api/{settings.api_version}/setup",
    tags=["setup"],
)


def get_request_settings() -> Settings:
    return settings


@router.get("/status", response_model=SetupStatusResponse)
def get_setup_status(
    db: Session = Depends(get_db),
    app_settings: Settings = Depends(get_request_settings),
) -> SetupStatusResponse:
    return build_setup_status(db, app_settings)
