from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.artifacts import (
    IncidentAnalysisArtifactError,
    load_json_object,
    resolve_incident_analysis_path,
)
from app.agents.models import IncidentAnalysisOutput
from app.agents.runtime import AgentRuntime
from app.core.config import Settings, settings
from app.core.runtime_paths import RuntimePaths, get_runtime_paths
from app.db.models import Job
from app.db.session import get_db
from app.logs.loki_client import LokiClientError, LokiQueryClient
from app.queue.messages import build_incident_analysis_requested_message
from app.queue.sqs_client import QueueConfigurationError, QueueSendError
from app.schemas.deliveries import IncidentDeliveryRequest, IncidentDeliveryResponse
from app.schemas.incident_detection import (
    LokiIncidentDetectionRequest,
    LokiIncidentDetectionResponse,
)
from app.schemas.incidents import (
    IncidentAnalysisTriggerResponse,
    IncidentResponse,
    ManualIncidentTriggerRequest,
    ManualIncidentTriggerResponse,
)
from app.services.connection_service import get_github_connection, get_loki_connection
from app.services.delivery_service import (
    DeliveryServiceError,
    IncidentDeliveryServiceRequest,
    build_incident_delivery_state,
    list_incident_delivery_records,
    process_incident_delivery,
)
from app.services.incident_analysis_service import (
    IncidentAnalysisServiceError,
    process_incident_analysis_job,
)
from app.services.incident_service import (
    create_manual_incident,
    build_incident_response,
    get_incident,
    get_incident_response,
    list_incident_responses,
    resolve_incident,
)
from app.services.incident_detection_service import detect_loki_incidents
from app.services.job_service import (
    INCIDENT_STATUS_ANALYSIS_COMPLETED,
    INCIDENT_STATUS_FAILED,
    INCIDENT_STATUS_NOTIFIED,
    JOB_STATUS_QUEUED,
    JOB_TYPE_INCIDENT_ANALYSIS,
    RESOURCE_TYPE_INCIDENT,
    create_queued_job,
    mark_job_failed,
    store_sqs_message_id,
)
from app.services.queue_service import QueueService, get_queue_service

router = APIRouter(
    prefix=f"/api/{settings.api_version}/incidents",
    tags=["incidents"],
)


def get_request_runtime_paths() -> RuntimePaths:
    return get_runtime_paths(settings.runtime_root)


def get_loki_query_client() -> LokiQueryClient:
    return LokiQueryClient(settings)


def get_request_agent_runtime() -> AgentRuntime | None:
    return None


def get_request_settings() -> Settings:
    return settings


def _not_found(resource_name: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "resource_not_found",
            "message": f"{resource_name} was not found.",
        },
    )


def _bad_request(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "invalid_loki_detection_request",
            "message": message,
        },
    )


def _analysis_bad_request(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "invalid_incident_analysis_request",
            "message": message,
        },
    )


def _delivery_bad_request(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={
            "code": "invalid_incident_delivery_request",
            "message": message,
        },
    )


def _queue_error(
    exc: QueueConfigurationError | QueueSendError,
) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "code": "queue_send_failed",
            "message": str(exc),
        },
    )


@router.post("/manual-trigger", response_model=ManualIncidentTriggerResponse)
def manual_trigger_incident(
    payload: ManualIncidentTriggerRequest,
    db: Session = Depends(get_db),
    queue_service: QueueService = Depends(get_queue_service),
) -> ManualIncidentTriggerResponse:
    if (
        payload.repository_connection_id is not None
        and get_github_connection(db, payload.repository_connection_id) is None
    ):
        raise _not_found("Repository connection")

    if (
        payload.log_connection_id is not None
        and get_loki_connection(db, payload.log_connection_id) is None
    ):
        raise _not_found("Loki connection")

    incident = create_manual_incident(db, payload)
    job = create_queued_job(
        db,
        job_type=JOB_TYPE_INCIDENT_ANALYSIS,
        resource_type=RESOURCE_TYPE_INCIDENT,
        resource_id=incident.id,
        payload={
            "incident_id": incident.id,
            "repository_connection_id": incident.repository_connection_id,
            "log_connection_id": incident.source_log_connection_id,
        },
    )

    message = build_incident_analysis_requested_message(
        job_id=job.id,
        incident_id=incident.id,
        repository_connection_id=incident.repository_connection_id,
        log_connection_id=incident.source_log_connection_id,
    )

    try:
        sqs_message_id = queue_service.send_message(message)
    except (QueueConfigurationError, QueueSendError) as exc:
        mark_job_failed(db, job, str(exc))
        incident.status = INCIDENT_STATUS_FAILED
        db.add(incident)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "queue_send_failed",
                "message": str(exc),
                "incident_id": incident.id,
                "job_id": job.id,
            },
        ) from exc

    store_sqs_message_id(db, job, sqs_message_id)

    return ManualIncidentTriggerResponse(
        incident_id=incident.id,
        analysis_job_id=job.id,
        status=incident.status,
    )


@router.post("/detect/loki", response_model=LokiIncidentDetectionResponse)
def detect_loki_incidents_endpoint(
    payload: LokiIncidentDetectionRequest,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
    queue_service: QueueService = Depends(get_queue_service),
    loki_client: LokiQueryClient = Depends(get_loki_query_client),
) -> LokiIncidentDetectionResponse:
    log_connection = get_loki_connection(db, payload.log_connection_id)
    if log_connection is None:
        raise _not_found("Loki connection")

    if (
        payload.repository_connection_id is not None
        and get_github_connection(db, payload.repository_connection_id) is None
    ):
        raise _not_found("Repository connection")

    try:
        result = detect_loki_incidents(
            db=db,
            runtime_paths=runtime_paths,
            log_connection=log_connection,
            repository_connection_id=payload.repository_connection_id,
            query=payload.query,
            start=payload.start,
            end=payload.end,
            limit=payload.limit,
            detection_mode=payload.detection_mode,
            loki_client=loki_client,
            queue_service=queue_service,
            app_settings=settings,
        )
    except ValueError as exc:
        raise _bad_request(str(exc)) from exc
    except LokiClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "code": "loki_query_failed",
                "message": str(exc),
            },
        ) from exc
    except (QueueConfigurationError, QueueSendError) as exc:
        raise _queue_error(exc) from exc

    return LokiIncidentDetectionResponse(
        created_incident_ids=result.created_incident_ids,
        updated_incident_ids=result.updated_incident_ids,
        analysis_job_ids=result.analysis_job_ids,
        matched_log_count=result.matched_log_count,
        fingerprint_count=result.fingerprint_count,
    )


@router.get("", response_model=list[IncidentResponse])
def list_incidents_endpoint(
    db: Session = Depends(get_db),
) -> list[IncidentResponse]:
    return list_incident_responses(db)


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident_endpoint(
    incident_id: str,
    db: Session = Depends(get_db),
) -> IncidentResponse:
    response = get_incident_response(db, incident_id)
    if response is None:
        raise _not_found("Incident")
    return response


@router.post("/{incident_id}/resolve", response_model=IncidentResponse)
def resolve_incident_endpoint(
    incident_id: str,
    db: Session = Depends(get_db),
) -> IncidentResponse:
    incident = get_incident(db, incident_id)
    if incident is None:
        raise _not_found("Incident")
    return build_incident_response(db, resolve_incident(db, incident))


@router.post("/{incident_id}/analyze", response_model=IncidentAnalysisTriggerResponse)
def analyze_incident_endpoint(
    incident_id: str,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
    agent_runtime: AgentRuntime | None = Depends(get_request_agent_runtime),
) -> IncidentAnalysisTriggerResponse:
    incident = get_incident(db, incident_id)
    if incident is None:
        raise _not_found("Incident")

    job = get_queued_incident_analysis_job(db, incident_id)
    if job is None:
        job = create_queued_job(
            db,
            job_type=JOB_TYPE_INCIDENT_ANALYSIS,
            resource_type=RESOURCE_TYPE_INCIDENT,
            resource_id=incident.id,
            payload={
                "incident_id": incident.id,
                "repository_connection_id": incident.repository_connection_id,
                "log_connection_id": incident.source_log_connection_id,
            },
        )

    try:
        result = process_incident_analysis_job(
            db=db,
            runtime_paths=runtime_paths,
            job_id=job.id,
            agent_runtime=agent_runtime,
            app_settings=settings,
        )
    except IncidentAnalysisServiceError as exc:
        raise _analysis_bad_request(str(exc)) from exc

    return IncidentAnalysisTriggerResponse(
        incident_id=result.incident_id,
        job_id=result.job_id,
        agent_run_id=result.agent_run_id,
        delivery_job_id=result.delivery_job_id,
        status=INCIDENT_STATUS_ANALYSIS_COMPLETED,
        analysis_path=str(result.analysis_path),
        tool_calls=result.tool_calls,
        analysis=result.output,
    )


@router.get("/{incident_id}/analysis", response_model=IncidentAnalysisOutput)
def get_incident_analysis_endpoint(
    incident_id: str,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
) -> IncidentAnalysisOutput:
    if get_incident(db, incident_id) is None:
        raise _not_found("Incident")

    return load_completed_incident_analysis(runtime_paths, incident_id)


@router.post("/{incident_id}/deliver", response_model=IncidentDeliveryResponse)
def deliver_incident_endpoint(
    incident_id: str,
    payload: IncidentDeliveryRequest,
    db: Session = Depends(get_db),
    runtime_paths: RuntimePaths = Depends(get_request_runtime_paths),
    app_settings: Settings = Depends(get_request_settings),
) -> IncidentDeliveryResponse:
    incident = get_incident(db, incident_id)
    if incident is None:
        raise _not_found("Incident")
    if incident.status not in {
        INCIDENT_STATUS_ANALYSIS_COMPLETED,
        INCIDENT_STATUS_NOTIFIED,
    }:
        raise _delivery_bad_request(
            "Incident must have completed analysis before delivery."
        )

    analysis = load_completed_incident_analysis(runtime_paths, incident_id)
    try:
        process_incident_delivery(
            db=db,
            request=IncidentDeliveryServiceRequest(
                incident=incident,
                analysis=analysis,
                deliver_slack=payload.deliver_slack,
                deliver_ticket=payload.deliver_ticket,
                force_retry=payload.force_retry,
            ),
            settings=app_settings,
        )
    except (DeliveryServiceError, ValueError) as exc:
        raise _delivery_bad_request(str(exc)) from exc

    deliveries = list_incident_delivery_records(db, incident_id)
    delivery_state = build_incident_delivery_state(incident_id, deliveries)
    return IncidentDeliveryResponse(
        incident_id=incident_id,
        status=delivery_state.overall_status or "not_started",
        deliveries=deliveries,
        delivery_state=delivery_state,
    )


def load_completed_incident_analysis(
    runtime_paths: RuntimePaths,
    incident_id: str,
) -> IncidentAnalysisOutput:
    analysis_path = resolve_incident_analysis_path(runtime_paths, incident_id)
    try:
        payload = load_json_object(analysis_path, "incident analysis")
        analysis = IncidentAnalysisOutput.model_validate(payload)
        analysis.validate_incident_id(incident_id)
    except IncidentAnalysisArtifactError as exc:
        if "Missing incident analysis" in str(exc):
            raise _not_found("Incident analysis") from exc
        raise _analysis_bad_request(str(exc)) from exc
    except (ValidationError, ValueError) as exc:
        raise _analysis_bad_request(str(exc)) from exc

    return analysis


def get_queued_incident_analysis_job(db: Session, incident_id: str) -> Job | None:
    statement = (
        select(Job)
        .where(
            Job.job_type == JOB_TYPE_INCIDENT_ANALYSIS,
            Job.status == JOB_STATUS_QUEUED,
            Job.resource_type == RESOURCE_TYPE_INCIDENT,
            Job.resource_id == incident_id,
        )
        .order_by(Job.created_at.asc())
        .limit(1)
    )
    return db.scalars(statement).first()
