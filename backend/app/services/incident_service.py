from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Incident
from app.schemas.incidents import IncidentResponse, ManualIncidentTriggerRequest
from app.services.delivery_service import (
    build_incident_delivery_state,
    list_incident_delivery_records,
)
from app.services.job_service import INCIDENT_STATUS_QUEUED


def create_manual_incident(
    db: Session,
    payload: ManualIncidentTriggerRequest,
) -> Incident:
    incident = Incident(
        title=payload.title,
        service_name=payload.service_name,
        environment=payload.environment,
        severity=payload.severity,
        status=INCIDENT_STATUS_QUEUED,
        source_log_connection_id=payload.log_connection_id,
        repository_connection_id=payload.repository_connection_id,
        summary=payload.summary,
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def get_incident(db: Session, incident_id: str) -> Incident | None:
    return db.get(Incident, incident_id)


def list_incidents(db: Session, limit: int = 100) -> list[Incident]:
    statement = select(Incident).order_by(Incident.created_at.desc()).limit(limit)
    return list(db.scalars(statement).all())


def resolve_incident(db: Session, incident: Incident) -> Incident:
    if incident.resolved_at is None:
        incident.resolved_at = datetime.now(timezone.utc)
        db.add(incident)
        db.commit()
        db.refresh(incident)
    return incident


def get_incident_response(db: Session, incident_id: str) -> IncidentResponse | None:
    incident = get_incident(db, incident_id)
    if incident is None:
        return None
    return build_incident_response(db, incident)


def list_incident_responses(db: Session, limit: int = 100) -> list[IncidentResponse]:
    return [build_incident_response(db, incident) for incident in list_incidents(db, limit)]


def build_incident_response(db: Session, incident: Incident) -> IncidentResponse:
    delivery_records = list_incident_delivery_records(db, incident.id)
    delivery_state = build_incident_delivery_state(incident.id, delivery_records)
    return IncidentResponse.model_validate(incident).model_copy(
        update={"delivery_state": delivery_state}
    )
