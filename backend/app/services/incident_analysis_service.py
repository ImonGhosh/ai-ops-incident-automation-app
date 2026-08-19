from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.agents.artifacts import (
    IncidentAnalysisArtifactError,
    load_sanitized_log_evidence,
    write_incident_analysis_output,
)
from app.agents.local_runtime import LocalAgentRuntime
from app.agents.models import (
    AgentRuntimeLimits,
    IncidentAnalysisIncidentContext,
    IncidentAnalysisInput,
    IncidentAnalysisOutput,
    RepositoryContext,
    RepositorySnapshotContext,
)
from app.agents.runtime import AgentRuntime, AgentRuntimeError
from app.core.config import Settings, settings as default_settings
from app.core.runtime_paths import RuntimePaths
from app.db.models import AgentRun, Incident, Job, RepositoryConnection, RepositorySnapshot
from app.repositories.inspection import RepositoryInspectionError, inspect_repository
from app.services.connection_service import get_github_connection
from app.services.incident_service import get_incident
from app.services.job_service import (
    INCIDENT_STATUS_ANALYSIS_COMPLETED,
    INCIDENT_STATUS_ANALYZING,
    INCIDENT_STATUS_FAILED,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_STATUS_QUEUED,
    JOB_STATUS_RUNNING,
    JOB_TYPE_INCIDENT_ANALYSIS,
    RESOURCE_TYPE_INCIDENT,
    get_job,
    mark_job_completed,
    mark_job_failed,
    mark_job_running,
)
from app.services.repository_snapshot_service import (
    SNAPSHOT_STATUS_COMPLETED,
    get_latest_successful_repository_snapshot,
)


AGENT_RUN_STATUS_RUNNING = "running"
AGENT_RUN_STATUS_COMPLETED = "completed"
AGENT_RUN_STATUS_FAILED = "failed"


class IncidentAnalysisServiceError(ValueError):
    """Raised when an incident analysis job cannot be processed."""


@dataclass(frozen=True)
class IncidentAnalysisServiceResult:
    incident_id: str
    job_id: str
    agent_run_id: str
    analysis_path: Path
    output: IncidentAnalysisOutput
    tool_calls: list[str] = field(default_factory=list)


def process_incident_analysis_job(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    job_id: str,
    agent_runtime: AgentRuntime | None = None,
    app_settings: Settings | None = None,
) -> IncidentAnalysisServiceResult:
    settings = app_settings or default_settings
    job = validate_incident_analysis_job(db, job_id)
    incident = resolve_job_incident(db, job)

    mark_job_running(db, job)
    mark_incident_status(db, incident, INCIDENT_STATUS_ANALYZING)

    agent_run = create_agent_run(
        db,
        incident_id=incident.id,
        job_id=job.id,
        runtime=(agent_runtime.runtime_name if agent_runtime is not None else "local"),
    )

    runtime = agent_runtime
    try:
        analysis_input = build_incident_analysis_input(
            db=db,
            runtime_paths=runtime_paths,
            incident=incident,
            app_settings=settings,
        )
        update_agent_run_input(db, agent_run, analysis_input)
        runtime = runtime or LocalAgentRuntime(
            db=db,
            runtime_paths=runtime_paths,
            app_settings=settings,
        )
        output = runtime.analyze_incident(analysis_input)
        output.validate_incident_id(incident.id)
        analysis_path = write_incident_analysis_output(runtime_paths, output)
        tool_calls = unique_tool_calls_from_runtime(runtime)

        mark_agent_run_completed(db, agent_run, output, tool_calls)
        mark_job_completed(db, job)
        incident.severity = output.severity
        incident.summary = output.summary
        mark_incident_status(db, incident, INCIDENT_STATUS_ANALYSIS_COMPLETED)

        return IncidentAnalysisServiceResult(
            incident_id=incident.id,
            job_id=job.id,
            agent_run_id=agent_run.id,
            analysis_path=analysis_path,
            output=output,
            tool_calls=tool_calls,
        )
    except Exception as exc:
        error_message = str(exc)
        mark_agent_run_failed(
            db,
            agent_run,
            error_message,
            unique_tool_calls_from_runtime(runtime),
        )
        mark_job_failed(db, job, error_message)
        mark_incident_status(db, incident, INCIDENT_STATUS_FAILED)
        if isinstance(exc, IncidentAnalysisServiceError):
            raise
        raise IncidentAnalysisServiceError(error_message) from exc


def validate_incident_analysis_job(db: Session, job_id: str) -> Job:
    job = get_job(db, job_id)
    if job is None:
        raise IncidentAnalysisServiceError(f"Incident analysis job was not found: {job_id}")
    if job.job_type != JOB_TYPE_INCIDENT_ANALYSIS:
        raise IncidentAnalysisServiceError("Job is not an incident analysis job.")
    if job.resource_type not in {None, RESOURCE_TYPE_INCIDENT}:
        raise IncidentAnalysisServiceError("Job does not belong to an incident.")
    if job.status not in {JOB_STATUS_QUEUED, JOB_STATUS_RUNNING}:
        raise IncidentAnalysisServiceError(
            f"Incident analysis job is not processable from status: {job.status}"
        )
    return job


def resolve_job_incident(db: Session, job: Job) -> Incident:
    incident_id = incident_id_from_job(job)
    incident = get_incident(db, incident_id)
    if incident is None:
        raise IncidentAnalysisServiceError(f"Incident was not found: {incident_id}")
    if job.resource_id is not None and job.resource_id != incident.id:
        raise IncidentAnalysisServiceError("Job resource_id does not match incident.")
    return incident


def incident_id_from_job(job: Job) -> str:
    if job.resource_id:
        return job.resource_id
    payload = parse_job_payload(job)
    incident_id = payload.get("incident_id")
    if not isinstance(incident_id, str) or not incident_id:
        raise IncidentAnalysisServiceError("Job payload does not contain incident_id.")
    return incident_id


def parse_job_payload(job: Job) -> dict[str, Any]:
    if not job.payload_json:
        return {}
    try:
        payload = json.loads(job.payload_json)
    except json.JSONDecodeError as exc:
        raise IncidentAnalysisServiceError("Job payload is invalid JSON.") from exc
    if not isinstance(payload, dict):
        raise IncidentAnalysisServiceError("Job payload must be a JSON object.")
    return payload


def build_incident_analysis_input(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    incident: Incident,
    app_settings: Settings,
) -> IncidentAnalysisInput:
    logs = load_sanitized_log_evidence(
        runtime_paths,
        incident.id,
        max_records=app_settings.agent_max_log_records,
    )
    repository = build_repository_context(
        db=db,
        runtime_paths=runtime_paths,
        incident=incident,
    )
    return IncidentAnalysisInput(
        incident=build_incident_context(incident),
        logs=logs,
        repository=repository,
        limits=AgentRuntimeLimits(
            max_log_records=app_settings.agent_max_log_records,
            max_tool_calls=app_settings.agent_max_tool_calls,
            max_search_results=app_settings.agent_max_search_results,
            max_file_read_bytes=app_settings.agent_max_file_read_bytes,
        ),
    )


def build_incident_context(incident: Incident) -> IncidentAnalysisIncidentContext:
    return IncidentAnalysisIncidentContext(
        id=incident.id,
        title=incident.title,
        service_name=incident.service_name,
        environment=incident.environment,
        severity=incident.severity,
        status=incident.status,
        fingerprint=incident.fingerprint,
        first_seen_at=incident.first_seen_at,
        last_seen_at=incident.last_seen_at,
        occurrence_count=incident.occurrence_count,
        summary=incident.summary,
    )


def build_repository_context(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    incident: Incident,
) -> RepositoryContext:
    repository = resolve_incident_repository(db, incident)
    snapshot = resolve_latest_repository_snapshot(db, repository.id)
    summary = inspect_repository_metadata(
        db=db,
        runtime_paths=runtime_paths,
        repository_connection_id=repository.id,
        commit_sha=snapshot.commit_sha,
    )
    return RepositoryContext(
        repository_connection_id=repository.id,
        provider=repository.provider,
        owner=repository.owner,
        repo=repository.repo,
        default_branch=repository.default_branch,
        snapshot=RepositorySnapshotContext(
            id=snapshot.id,
            repository_connection_id=repository.id,
            commit_sha=snapshot.commit_sha or "",
            branch=snapshot.branch,
            snapshot_local_path=snapshot.local_path,
        ),
        config_files=summary.config_files,
        github_workflows=summary.github_workflows,
    )


def resolve_incident_repository(
    db: Session,
    incident: Incident,
) -> RepositoryConnection:
    if not incident.repository_connection_id:
        raise IncidentAnalysisServiceError("Incident has no repository connection.")
    repository = get_github_connection(db, incident.repository_connection_id)
    if repository is None:
        raise IncidentAnalysisServiceError("Repository connection was not found.")
    return repository


def resolve_latest_repository_snapshot(
    db: Session,
    repository_connection_id: str,
) -> RepositorySnapshot:
    snapshot = get_latest_successful_repository_snapshot(db, repository_connection_id)
    if snapshot is None:
        raise IncidentAnalysisServiceError(
            "Repository connection has no successful snapshot."
        )
    if snapshot.status != SNAPSHOT_STATUS_COMPLETED:
        raise IncidentAnalysisServiceError("Repository snapshot is not completed.")
    if not snapshot.commit_sha:
        raise IncidentAnalysisServiceError("Repository snapshot has no commit SHA.")
    if not snapshot.local_path:
        raise IncidentAnalysisServiceError("Repository snapshot has no local path.")
    return snapshot


def inspect_repository_metadata(
    *,
    db: Session,
    runtime_paths: RuntimePaths,
    repository_connection_id: str,
    commit_sha: str | None,
):
    try:
        return inspect_repository(
            db,
            runtime_paths,
            repository_connection_id,
            commit_sha=commit_sha,
        )
    except RepositoryInspectionError as exc:
        raise IncidentAnalysisServiceError(str(exc)) from exc


def create_agent_run(
    db: Session,
    *,
    incident_id: str,
    job_id: str,
    runtime: str,
) -> AgentRun:
    now = utc_now()
    agent_run = AgentRun(
        incident_id=incident_id,
        job_id=job_id,
        runtime=runtime,
        status=AGENT_RUN_STATUS_RUNNING,
        started_at=now,
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)
    return agent_run


def update_agent_run_input(
    db: Session,
    agent_run: AgentRun,
    analysis_input: IncidentAnalysisInput,
) -> AgentRun:
    agent_run.input_json = serialize_json(analysis_input.model_dump(mode="json"))
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)
    return agent_run


def mark_agent_run_completed(
    db: Session,
    agent_run: AgentRun,
    output: IncidentAnalysisOutput,
    tool_calls: list[str] | None = None,
) -> AgentRun:
    agent_run.status = AGENT_RUN_STATUS_COMPLETED
    agent_run.output_json = serialize_json(output.model_dump(mode="json"))
    agent_run.tool_calls_json = serialize_json_list(tool_calls or [])
    agent_run.error_message = None
    agent_run.completed_at = utc_now()
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)
    return agent_run


def mark_agent_run_failed(
    db: Session,
    agent_run: AgentRun,
    error_message: str,
    tool_calls: list[str] | None = None,
) -> AgentRun:
    agent_run.status = AGENT_RUN_STATUS_FAILED
    agent_run.tool_calls_json = serialize_json_list(tool_calls or [])
    agent_run.error_message = error_message
    agent_run.completed_at = utc_now()
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)
    return agent_run


def mark_incident_status(db: Session, incident: Incident, status: str) -> Incident:
    incident.status = status
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def serialize_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def serialize_json_list(payload: list[str]) -> str:
    return json.dumps(payload, separators=(",", ":"), sort_keys=False)


def unique_tool_calls_from_runtime(runtime: AgentRuntime | None) -> list[str]:
    if runtime is None:
        return []

    raw_tool_calls = getattr(runtime, "last_tool_calls", [])
    if not isinstance(raw_tool_calls, list):
        return []

    unique_tool_calls: list[str] = []
    for raw_tool_call in raw_tool_calls:
        if not isinstance(raw_tool_call, str):
            continue
        tool_call = raw_tool_call.strip()
        if tool_call and tool_call not in unique_tool_calls:
            unique_tool_calls.append(tool_call)
    return unique_tool_calls


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
