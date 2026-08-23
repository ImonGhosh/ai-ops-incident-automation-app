from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.schemas.deliveries import DeliveryRecordResponse
from app.services.delivery_service import get_delivery_record

router = APIRouter(
    prefix=f"/api/{settings.api_version}/deliveries",
    tags=["deliveries"],
)


@router.get("/{delivery_id}", response_model=DeliveryRecordResponse)
def get_delivery_endpoint(
    delivery_id: str,
    db: Session = Depends(get_db),
) -> DeliveryRecordResponse:
    delivery = get_delivery_record(db, delivery_id)
    if delivery is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "resource_not_found",
                "message": "Delivery record was not found.",
            },
        )
    return delivery
