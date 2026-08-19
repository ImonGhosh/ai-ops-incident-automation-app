from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


IncidentSeverity = Literal["low", "medium", "high", "critical"]
AnalysisEvidenceType = Literal["log", "code", "config"]


class AgentRuntimeLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_log_records: int = Field(gt=0)
    max_tool_calls: int = Field(gt=0)
    max_search_results: int = Field(gt=0)
    max_file_read_bytes: int = Field(gt=0)


class IncidentAnalysisIncidentContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=36)
    title: str = Field(min_length=1, max_length=300)
    service_name: str = Field(min_length=1, max_length=200)
    environment: str = Field(min_length=1, max_length=100)
    severity: str = Field(min_length=1, max_length=50)
    status: str = Field(min_length=1, max_length=50)
    fingerprint: str | None = None
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None
    occurrence_count: int = Field(ge=1)
    summary: str | None = None


class SanitizedLogEvidenceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    timestamp: datetime | None = None
    severity_text: str | None = None
    service: str | None = None
    environment: str | None = None
    message: str | None = None
    body: str = Field(min_length=1)
    error_category: str | None = None
    error_type: str | None = None
    error_message: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    attributes: dict[str, Any] = Field(default_factory=dict)


class RepositorySnapshotContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=36)
    repository_connection_id: str = Field(min_length=1, max_length=36)
    commit_sha: str = Field(min_length=1, max_length=64)
    branch: str | None = None
    snapshot_local_path: str | None = Field(
        default=None,
        description="Internal path used only by guarded repository tools.",
    )


class RepositoryContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repository_connection_id: str = Field(min_length=1, max_length=36)
    provider: str = Field(default="github", min_length=1, max_length=50)
    owner: str = Field(min_length=1, max_length=200)
    repo: str = Field(min_length=1, max_length=200)
    default_branch: str = Field(min_length=1, max_length=200)
    snapshot: RepositorySnapshotContext
    config_files: list[str] = Field(default_factory=list)
    github_workflows: list[str] = Field(default_factory=list)


class IncidentAnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident: IncidentAnalysisIncidentContext
    logs: list[SanitizedLogEvidenceRecord] = Field(min_length=1)
    repository: RepositoryContext | None = None
    limits: AgentRuntimeLimits


class AnalysisEvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: AnalysisEvidenceType
    source: str = Field(min_length=1)
    detail: str = Field(min_length=1)


class IncidentAnalysisOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1, max_length=36)
    summary: str = Field(min_length=1)
    severity: IncidentSeverity
    confidence: float = Field(ge=0.0, le=1.0)
    suspected_root_cause: str = Field(min_length=1)
    evidence: list[AnalysisEvidenceItem] = Field(min_length=1)
    recommended_actions: list[str] = Field(min_length=1)
    slack_message: str = Field(min_length=1)
    ticket_title: str = Field(min_length=1)
    ticket_body: str = Field(min_length=1)

    @model_validator(mode="after")
    def require_log_evidence(self) -> "IncidentAnalysisOutput":
        if not any(item.type == "log" for item in self.evidence):
            raise ValueError("Analysis output must include at least one log evidence item.")
        empty_actions = [
            index for index, action in enumerate(self.recommended_actions) if not action.strip()
        ]
        if empty_actions:
            raise ValueError("Recommended actions must not contain empty values.")
        return self

    def validate_incident_id(self, expected_incident_id: str) -> None:
        if self.incident_id != expected_incident_id:
            raise ValueError(
                "Analysis output incident_id does not match the requested incident."
            )
