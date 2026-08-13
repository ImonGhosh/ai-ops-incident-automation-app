# Database Details

## Overview

The backend currently uses SQLite for local development. The schema is intentionally simple and should later move to a managed database without changing the main API contracts.

The database is the control-plane source of truth for:

- repository connections
- Loki/log source connections
- asynchronous jobs
- repository snapshots
- incidents
- agent runs
- Slack/ticket delivery attempts

Phase 4 does not require a new table for raw log evidence. Log evidence is planned to be stored as files under:

```text
backend/runtime/incidents/{incident_id}/logs.json
```

## Tables

### repository_connections

Stores configured source-code repositories.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the repository connection. |
| `name` | Human-readable connection name. |
| `provider` | Repository provider, currently `github`. |
| `owner` | Repository owner or organization. |
| `repo` | Repository name. |
| `default_branch` | Branch used for sync when no branch override is provided. |
| `connection_status` | Current connection state, such as `configured`. |
| `last_sync_job_id` | Optional FK to the latest repository sync job. |
| `created_at` | Timestamp when the connection was created. |
| `updated_at` | Timestamp when the connection was last updated. |

### log_source_connections

Stores configured Loki-compatible log sources.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the log source connection. |
| `name` | Human-readable log source name. |
| `provider` | Log provider, currently `loki`. |
| `base_url` | Base URL for the Loki-compatible API. |
| `default_query` | Default LogQL query for this source. |
| `environment` | Environment label, such as `local`. |
| `connection_status` | Current connection state, such as `configured`. |
| `created_at` | Timestamp when the connection was created. |
| `updated_at` | Timestamp when the connection was last updated. |

### jobs

Tracks asynchronous backend work.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the job. |
| `job_type` | Work type, such as `repo_sync` or `incident_analysis`. |
| `status` | Job state: `queued`, `running`, `completed`, `failed`, or `cancelled`. |
| `resource_type` | Type of resource the job belongs to, such as `incident`. |
| `resource_id` | ID of the related resource. |
| `sqs_message_id` | SQS message ID, or a local-mode message ID. |
| `payload_json` | Serialized job payload. |
| `error_message` | Failure reason if the job failed. |
| `created_at` | Timestamp when the job was created. |
| `started_at` | Timestamp when processing started. |
| `completed_at` | Timestamp when processing finished. |
| `updated_at` | Timestamp when the job was last updated. |

### repository_snapshots

Stores commit-addressed repository sync results.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the snapshot record. |
| `repository_connection_id` | FK to the repository connection. |
| `branch` | Branch synced for this snapshot. |
| `commit_sha` | Commit SHA represented by the snapshot. |
| `local_path` | Local filesystem path to the snapshot. |
| `status` | Snapshot state, such as `syncing`, `completed`, or `failed`. |
| `job_id` | Optional FK to the sync job that created this snapshot. |
| `completed_at` | Timestamp when snapshot creation completed. |
| `error_message` | Failure reason if snapshot creation failed. |
| `created_at` | Timestamp when the snapshot record was created. |
| `updated_at` | Timestamp when the snapshot record was last updated. |

Notes:

- A repository and commit SHA pair should be unique.
- Snapshot directories are treated as immutable repository views.

### incidents

Stores detected or manually created operational incidents.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the incident. |
| `title` | Short incident title. |
| `service_name` | Service affected by the incident. |
| `environment` | Environment where the incident occurred. |
| `severity` | Severity value, such as `low`, `medium`, `high`, or `critical`. |
| `status` | Incident workflow state. |
| `fingerprint` | Deduplication key for repeated occurrences. |
| `source_log_connection_id` | Optional FK to the Loki/log source connection. |
| `repository_connection_id` | Optional FK to the related repository connection. |
| `first_seen_at` | Timestamp of the first matching occurrence. |
| `last_seen_at` | Timestamp of the latest matching occurrence. |
| `occurrence_count` | Number of occurrences grouped into this incident. |
| `summary` | Short human-readable incident summary. |
| `created_at` | Timestamp when the incident was created. |
| `updated_at` | Timestamp when the incident was last updated. |

Expected incident statuses:

```text
new
queued
analyzing
analysis_completed
notified
failed
```

### agent_runs

Stores local or cloud agent execution attempts for incident analysis.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the agent run. |
| `incident_id` | FK to the incident being analyzed. |
| `job_id` | Optional FK to the incident analysis job. |
| `runtime` | Agent runtime, such as `local` or future `aws_agentcore`. |
| `status` | Run state, such as `queued`, `running`, `completed`, or `failed`. |
| `input_json` | Serialized agent input payload. |
| `output_json` | Serialized structured agent output. |
| `error_message` | Failure reason if the run failed. |
| `created_at` | Timestamp when the run was created. |
| `started_at` | Timestamp when execution started. |
| `completed_at` | Timestamp when execution finished. |

### delivery_records

Stores outbound delivery attempts, such as Slack messages or ticket creation.

| Column | Description |
| --- | --- |
| `id` | Primary key UUID for the delivery record. |
| `incident_id` | FK to the incident being delivered. |
| `delivery_type` | Delivery kind, such as `slack` or `ticket`. |
| `target` | Destination identifier, such as channel, webhook, or ticket project. |
| `status` | Delivery state, such as `queued`, `sent`, or `failed`. |
| `external_id` | ID returned by the external system. |
| `external_url` | Link to the external Slack message, ticket, or issue. |
| `payload_json` | Serialized outbound payload. |
| `error_message` | Failure reason if delivery failed. |
| `created_at` | Timestamp when the delivery record was created. |
| `updated_at` | Timestamp when the delivery record was last updated. |

## Minimal ER Diagram

```text
repository_connections
  id PK
  .
  . . .< repository_snapshots.repository_connection_id
  . . .< incidents.repository_connection_id
  . . .< repository_connections.last_sync_job_id -> jobs.id

log_source_connections
  id PK
  .
  . . .< incidents.source_log_connection_id

jobs
  id PK
  .
  . . .< repository_snapshots.job_id
  . . .< agent_runs.job_id

incidents
  id PK
  .
  . . .< agent_runs.incident_id
  . . .< delivery_records.incident_id
  . . . runtime/incidents/{incident_id}/logs.json

repository_snapshots
  id PK

agent_runs
  id PK

delivery_records
  id PK
```

## Relationship Summary

| Relationship | Meaning |
| --- | --- |
| `repository_connections` -> `repository_snapshots` | One repository connection can have many commit snapshots. |
| `repository_connections` -> `incidents` | One repository connection can be associated with many incidents. |
| `log_source_connections` -> `incidents` | One Loki connection can produce many incidents. |
| `jobs` -> `repository_snapshots` | A repository sync job can create a snapshot. |
| `jobs` -> `agent_runs` | An incident analysis job can drive an agent run. |
| `incidents` -> `agent_runs` | One incident can have multiple analysis attempts. |
| `incidents` -> `delivery_records` | One incident can have multiple Slack or ticket delivery attempts. |
| `incidents` -> `runtime/incidents/{incident_id}/logs.json` | Phase 4 stores raw Loki evidence outside the database. |

## Planned Evolution

Near-term phases should keep the schema stable unless a clear need appears.

Likely future additions:

- stronger uniqueness or suppression windows for incident fingerprints
- structured incident analysis fields if JSON-only storage becomes limiting
- integration credential references for Slack, ticketing, and GitHub app installs
- tenant or project ownership tables before non-demo production use
- audit logs for connection changes and incident actions
