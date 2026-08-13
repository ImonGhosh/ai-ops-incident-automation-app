from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.schemas.jobs import JobResponse
from app.services.job_service import get_job

router = APIRouter(
    prefix=f"/api/{settings.api_version}/jobs",
    tags=["jobs"],
)


@router.get("/{job_id}", response_model=JobResponse)
def get_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
) -> JobResponse:
    job = get_job(db, job_id)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "resource_not_found",
                "message": "Job was not found.",
            },
        )
    return job
