from fastapi import APIRouter

from app.core.config import settings
from app.schemas.runtime import RuntimeStatusResponse
from app.services.runtime_status_service import build_runtime_status

router = APIRouter(
    prefix=f"/api/{settings.api_version}/runtime",
    tags=["runtime"],
)


@router.get("/status", response_model=RuntimeStatusResponse)
def get_runtime_status() -> RuntimeStatusResponse:
    return build_runtime_status(settings)
