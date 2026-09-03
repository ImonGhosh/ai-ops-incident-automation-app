from typing import Literal, cast


IncidentSeverity = Literal["low", "medium", "high", "critical"]

INCIDENT_SEVERITY_LOW: IncidentSeverity = "low"
INCIDENT_SEVERITY_MEDIUM: IncidentSeverity = "medium"
INCIDENT_SEVERITY_HIGH: IncidentSeverity = "high"
INCIDENT_SEVERITY_CRITICAL: IncidentSeverity = "critical"

INCIDENT_SEVERITIES: tuple[IncidentSeverity, ...] = (
    INCIDENT_SEVERITY_LOW,
    INCIDENT_SEVERITY_MEDIUM,
    INCIDENT_SEVERITY_HIGH,
    INCIDENT_SEVERITY_CRITICAL,
)
INCIDENT_SEVERITY_SET = set(INCIDENT_SEVERITIES)


def normalize_incident_severity(value: str) -> IncidentSeverity:
    normalized = value.strip().lower()
    if normalized not in INCIDENT_SEVERITY_SET:
        allowed = ", ".join(INCIDENT_SEVERITIES)
        raise ValueError(f"severity must be one of: {allowed}.")
    return cast(IncidentSeverity, normalized)
