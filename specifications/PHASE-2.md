# Phase 2: Local Backend Control Plane

## Objective

Build the main AI-Ops backend as a local FastAPI control plane.

Phase 2 does not implement repository cloning, Loki querying, agent analysis, Slack delivery, ticket creation, or the Flutter dashboard. Those are later phases. This phase creates the backend foundation that those workflows will use:

- API structure.
- SQLite persistence.
- Configuration management.
- SQS-backed asynchronous job creation.
- Local runtime directory conventions.
- Connection records for GitHub and Loki.
- Incident and job records.
- Health/readiness/version endpoints.
- A clean service layout that can later be wrapped with Mangum and deployed to AWS Lambda.

The expected result is a locally runnable backend that can store connection configuration, create job records, enqueue job messages, and expose status through API calls.

## Why This Phase Exists

The final system will contain several moving parts: Flutter, FastAPI, Lambda, API Gateway, SQS, repository storage, Loki, AgentCore, Slack, and a ticketing system.

Trying to build all of that at once would make failures hard to isolate. Phase 2 intentionally creates the backend control plane first so later phases can plug into stable contracts.

The backend should become the central source of truth for:

- What repositories are connected.
- What log sources are connected.
- What incidents exist.
- What jobs are pending/running/completed/failed.
- What agent runs happened.
- What external delivery attempts happened.

## Target Local Architecture

```text
Local API client / future Flutter app
  |
  v
FastAPI backend running with uvicorn
  |
  |-- SQLite database
  |     |-- repository connections
  |     |-- log source connections
  |     |-- incidents
  |     |-- jobs
  |     |-- agent runs
  |     |-- delivery records
  |
  |-- SQS queue
  |     |-- repo.sync.requested
  |     |-- incident.analysis.requested
  |
  |-- local runtime directory
        |-- runtime/repos
        |-- runtime/incidents
        |-- runtime/tmp
```

## Final Production Direction

Phase 2 should be implemented in a way that does not block the planned AWS deployment:

```text
Flutter APK
  -> API Gateway
      -> FastAPI + Mangum on AWS Lambda
          -> managed database
          -> AWS SQS
          -> Secrets Manager
          -> AWS AgentCore in later phases
```

For now, FastAPI should run directly with `uvicorn`. Mangum can be added later, but the app structure should not assume a long-running local server only.

## Architectural Decisions

### Backend Framework

Use **FastAPI**.

Reasons:

- Matches the demo app stack.
- Works well locally with `uvicorn`.
- Can later be wrapped with Mangum for Lambda/API Gateway.
- Strong request/response validation through Pydantic.

### Local Database

Use **SQLite** for Phase 2.

Reasons:

- Fast local setup.
- No database container required.
- Sufficient for connection records, incidents, and jobs.
- Easy to replace later with PostgreSQL or another managed database.

The code should still isolate database access so the future database change does not require rewriting route handlers.

### Queue

Use **SQS** as the queue contract from the start.

Preferred local-development options:

1. Use a real AWS SQS development queue if AWS credentials are already available.
2. Use LocalStack SQS if avoiding AWS calls during local development.

The backend should access SQS through a small queue adapter so the application code does not care whether the queue is real AWS SQS or LocalStack.

### Repository Storage

Use local folders only in Phase 2:

```text
runtime/repos
runtime/incidents
runtime/tmp
```

Phase 2 should create and validate these directories but should not implement actual repository cloning. Repository sync jobs can be created and enqueued as placeholders. Actual clone/fetch logic belongs to Phase 3.

### Agent Runtime

Do not implement an agent in Phase 2.

Define only enough database and job structure to support future agent runs. The real `LocalAgentRuntime` starts in Phase 5.

### Log Source

Store Loki connection configuration in Phase 2, but do not query Loki yet.

Actual local Loki integration and incident detection starts in Phase 4.

### Secrets

Use `.env` for local development.

Do not hardcode secrets in code, tests, examples, or committed config files.

Examples of values that should come from environment/config:

- SQS queue URL.
- AWS region.
- SQLite database path.
- Runtime root path.
- GitHub token or app credentials, if used.
- Loki URL and token, if used.

### API Versioning

Use a clear API prefix from the beginning, for example:

```text
/api/v1
```

Health-style endpoints may remain unversioned if preferred:

```text
/health
/ready
/version
```

## Suggested Project Structure

Recommended backend folder:

```text
backend/
  app/
    __init__.py
    main.py
    core/
      config.py
      logging.py
      runtime_paths.py
    db/
      base.py
      session.py
      models.py
      init_db.py
    schemas/
      connections.py
      incidents.py
      jobs.py
      common.py
    api/
      __init__.py
      routes/
        health.py
        connections.py
        repos.py
        incidents.py
        jobs.py
    services/
      connection_service.py
      job_service.py
      incident_service.py
      queue_service.py
    queue/
      sqs_client.py
      messages.py
    tests/
      test_health.py
      test_connections.py
      test_jobs.py
  requirements.txt
  .env.example
```

This structure can be adjusted if the repository already has a stronger convention, but the separation should remain:

- routes handle HTTP.
- schemas define request/response contracts.
- services own business behavior.
- db modules own persistence.
- queue modules own SQS details.

## Data Model Requirements

Phase 2 should define the following database entities.

### Repository Connection

Stores a configured repository target.

Suggested fields:

- `id`
- `name`
- `provider`, initially `github`
- `owner`
- `repo`
- `default_branch`
- `connection_status`
- `last_sync_job_id`
- `created_at`
- `updated_at`

Do not store raw GitHub tokens directly in this table. Store a secret reference or omit the credential field until credential handling is implemented.

### Log Source Connection

Stores a configured Loki-compatible log source.

Suggested fields:

- `id`
- `name`
- `provider`, initially `loki`
- `base_url`
- `default_query`
- `environment`
- `connection_status`
- `created_at`
- `updated_at`

Do not store raw Loki tokens directly in this table. Store a secret reference or use environment variables locally.

### Job

Tracks asynchronous work.

Suggested fields:

- `id`
- `job_type`
- `status`
- `resource_type`
- `resource_id`
- `sqs_message_id`
- `payload_json`
- `error_message`
- `created_at`
- `started_at`
- `completed_at`
- `updated_at`

Required job statuses:

- `queued`
- `running`
- `completed`
- `failed`
- `cancelled`

Required initial job types:

- `repo_sync`
- `incident_analysis`

### Incident

Tracks an operational issue.

Suggested fields:

- `id`
- `title`
- `service_name`
- `environment`
- `severity`
- `status`
- `fingerprint`
- `source_log_connection_id`
- `repository_connection_id`
- `first_seen_at`
- `last_seen_at`
- `occurrence_count`
- `summary`
- `created_at`
- `updated_at`

Required initial incident statuses:

- `new`
- `queued`
- `analyzing`
- `analysis_completed`
- `notified`
- `failed`

### Agent Run

Placeholder record for future agent execution.

Suggested fields:

- `id`
- `incident_id`
- `job_id`
- `runtime`
- `status`
- `input_json`
- `output_json`
- `error_message`
- `created_at`
- `started_at`
- `completed_at`

### Delivery Record

Placeholder record for Slack and ticket delivery.

Suggested fields:

- `id`
- `incident_id`
- `delivery_type`
- `target`
- `status`
- `external_id`
- `external_url`
- `payload_json`
- `error_message`
- `created_at`
- `updated_at`

Initial delivery types:

- `slack`
- `ticket`

## API Requirements

Use JSON request and response bodies. Return stable IDs for created resources.

### Health And Metadata

Required endpoints:

- `GET /health`
- `GET /ready`
- `GET /version`

Expected behavior:

- `/health` confirms the API process is alive.
- `/ready` confirms the database can be reached and required runtime directories exist.
- `/version` returns app name, version, environment, and API version.

### GitHub Connection Endpoints

Required endpoints:

- `POST /api/v1/connections/github`
- `GET /api/v1/connections/github`
- `GET /api/v1/connections/github/{connection_id}`

`POST /api/v1/connections/github` should create a repository connection record.

Example request:

```json
{
  "name": "Demo Order Service",
  "owner": "local",
  "repo": "demo_order_service",
  "default_branch": "main"
}
```

Example response:

```json
{
  "id": "uuid",
  "name": "Demo Order Service",
  "provider": "github",
  "owner": "local",
  "repo": "demo_order_service",
  "default_branch": "main",
  "connection_status": "configured"
}
```

### Loki Connection Endpoints

Required endpoints:

- `POST /api/v1/connections/loki`
- `GET /api/v1/connections/loki`
- `GET /api/v1/connections/loki/{connection_id}`

`POST /api/v1/connections/loki` should create a log source connection record.

Example request:

```json
{
  "name": "Local Loki",
  "base_url": "http://localhost:3100",
  "default_query": "{service=\"demo-order-service\"}",
  "environment": "local"
}
```

### Repository Sync Job Endpoint

Required endpoints:

- `POST /api/v1/repos/{repo_id}/sync`
- `GET /api/v1/repos/{repo_id}/sync-jobs/{job_id}`

In Phase 2, this endpoint should:

1. Validate that the repository connection exists.
2. Create a `repo_sync` job with status `queued`.
3. Send a `repo.sync.requested` message to SQS.
4. Store the SQS message ID on the job if available.
5. Return the job ID.

It should not clone the repo yet. Actual sync behavior starts in Phase 3.

### Manual Incident Trigger Endpoint

Required endpoint:

- `POST /api/v1/incidents/manual-trigger`

In Phase 2, this endpoint should create a basic incident record and enqueue an `incident_analysis` job. It does not need to query Loki or run an agent yet.

Example request:

```json
{
  "title": "Manual demo incident",
  "service_name": "demo-order-service",
  "environment": "local",
  "severity": "medium",
  "repository_connection_id": "uuid",
  "log_connection_id": "uuid",
  "summary": "Placeholder incident created from manual trigger."
}
```

### Incident Read Endpoints

Required endpoints:

- `GET /api/v1/incidents`
- `GET /api/v1/incidents/{incident_id}`

Support basic pagination later if needed. For Phase 2, a small list response is enough.

### Job Read Endpoint

Required endpoint:

- `GET /api/v1/jobs/{job_id}`

This should return job type, status, resource references, timestamps, and any error message.

## SQS Message Contracts

Phase 2 should define explicit message shapes even if no worker consumes them yet.

### Repository Sync Requested

```json
{
  "event_type": "repo.sync.requested",
  "job_id": "uuid",
  "repository_connection_id": "uuid",
  "requested_at": "2026-08-05T00:00:00Z"
}
```

### Incident Analysis Requested

```json
{
  "event_type": "incident.analysis.requested",
  "job_id": "uuid",
  "incident_id": "uuid",
  "repository_connection_id": "uuid",
  "log_connection_id": "uuid",
  "requested_at": "2026-08-05T00:00:00Z"
}
```

## Configuration Requirements

Create `.env.example` for local setup.

Suggested variables:

```text
APP_NAME=ai-ops-incident-backend
APP_ENV=local
API_VERSION=v1
DATABASE_URL=sqlite:///./runtime/backend.sqlite3
RUNTIME_ROOT=./runtime
AWS_REGION=us-east-1
SQS_QUEUE_URL=
SQS_ENDPOINT_URL=
LOG_LEVEL=INFO
```

Notes:

- `SQS_ENDPOINT_URL` can point to LocalStack, for example `http://localhost:4566`.
- If using real AWS SQS, leave `SQS_ENDPOINT_URL` empty and provide AWS credentials through the normal AWS SDK mechanism.
- The real `.env` file should not be committed.

## Runtime Directory Requirements

On startup or readiness check, the backend should ensure these directories exist:

```text
runtime/
  repos/
  incidents/
  tmp/
```

Phase 2 does not need to write repository snapshots or incident artifacts yet, but later phases should not need to redesign the directory structure.

## Testing Requirements

Add focused backend tests.

Minimum tests:

- health endpoint returns alive status.
- readiness endpoint checks database and runtime directories.
- GitHub connection can be created and retrieved.
- Loki connection can be created and retrieved.
- repo sync endpoint creates a queued job.
- manual incident trigger creates an incident and queued analysis job.
- job status endpoint returns expected job details.
- invalid IDs return appropriate 404 responses.

SQS behavior can be tested in one of two ways:

- mock the queue adapter in unit tests.
- use LocalStack for an integration test.

Do not make normal unit tests depend on live AWS credentials.

## Logging Requirements

Backend logs should be structured or at least consistent enough to debug local behavior.

Each important operation should log:

- request received, where useful.
- connection created.
- job created.
- SQS message sent or failed.
- incident created.
- readiness failure details.

Avoid logging secrets, tokens, raw auth headers, or full integration credentials.

## Error Handling Requirements

Use consistent error responses.

Recommended shape:

```json
{
  "detail": {
    "code": "resource_not_found",
    "message": "Repository connection was not found."
  }
}
```

At minimum, Phase 2 should handle:

- invalid request body: `422`
- missing resource: `404`
- queue send failure: `502` or `503`
- database failure: `500`
- readiness failure: `503`

## Suggested Implementation Tasks

### Task 1: Create Backend Skeleton

Create the backend directory, FastAPI app entrypoint, router layout, and a local run command.

Expected result:

- `uvicorn` can start the app.
- `/health` returns success.

### Task 2: Add Configuration Layer

Implement environment-based settings and `.env.example`.

Expected result:

- app name, environment, database URL, runtime root, AWS region, SQS queue URL, and optional SQS endpoint URL come from config.

### Task 3: Add Runtime Directory Management

Create a helper that resolves and creates required runtime directories.

Expected result:

- `runtime/repos`, `runtime/incidents`, and `runtime/tmp` exist after startup or readiness check.

### Task 4: Add SQLite Database Layer

Implement database session setup, base models, and database initialization.

Expected result:

- SQLite database file is created locally.
- database connectivity can be checked from `/ready`.

### Task 5: Add Core Database Models

Implement models for:

- repository connections.
- log source connections.
- jobs.
- incidents.
- agent runs.
- delivery records.

Expected result:

- tables are created and can be queried.

### Task 6: Add Pydantic Schemas

Create request and response schemas for connections, jobs, incidents, and common errors.

Expected result:

- route handlers use typed request and response models.

### Task 7: Implement Connection APIs

Implement GitHub and Loki connection create/list/detail endpoints.

Expected result:

- connection records can be created and retrieved through API calls.

### Task 8: Implement SQS Queue Adapter

Create a queue service for sending typed JSON messages to SQS.

Expected result:

- application services call the queue adapter instead of boto3 directly.
- queue failures are handled cleanly.

### Task 9: Implement Job Service

Create reusable job creation and job lookup logic.

Expected result:

- queued jobs are persisted before SQS messages are sent.
- SQS message IDs are stored when available.

### Task 10: Implement Repository Sync Job API

Implement `POST /api/v1/repos/{repo_id}/sync` and job status lookup.

Expected result:

- a repository sync request creates a `repo_sync` job and sends a `repo.sync.requested` message.

### Task 11: Implement Manual Incident Trigger API

Implement `POST /api/v1/incidents/manual-trigger`.

Expected result:

- an incident is created.
- an `incident_analysis` job is created.
- an `incident.analysis.requested` message is sent to SQS.

### Task 12: Implement Incident And Job Read APIs

Implement incident list/detail and job detail endpoints.

Expected result:

- clients can track incident and job state.

### Task 13: Add Tests

Add unit and API tests for the required endpoints and services.

Expected result:

- tests pass without requiring real AWS credentials.
- SQS sending is mocked unless running an explicit integration test.

### Task 14: Add Local Usage Documentation

Document how to:

- create `.env` from `.env.example`.
- run the backend locally.
- initialize the SQLite database.
- configure SQS or LocalStack.
- call the main endpoints.
- run tests.

## Phase 2 Deliverables

Phase 2 should produce:

- A dedicated FastAPI backend project structure.
- Local `uvicorn` startup path.
- SQLite-backed persistence.
- Core data models.
- GitHub connection APIs.
- Loki connection APIs.
- Job creation and lookup APIs.
- Manual incident creation API.
- SQS queue adapter.
- Typed SQS message contracts.
- Runtime directory setup.
- `.env.example`.
- Basic backend tests.
- Local usage documentation.

## Out Of Scope For Phase 2

Do not implement these in Phase 2:

- Actual repository clone/fetch.
- Repository file search or code navigation.
- Local Loki querying.
- Loki polling or alert webhook handling.
- Incident deduplication.
- Agent runtime implementation.
- LLM calls.
- Slack message delivery.
- Ticket creation.
- Flutter frontend.
- Lambda/API Gateway deployment.
- AWS AgentCore deployment.
- OAuth or GitHub App installation flow.

Phase 2 should build the control-plane foundation only.

## Completion Criteria

Phase 2 is complete when a developer can:

1. Start the backend locally with `uvicorn`.
2. See `/health`, `/ready`, and `/version` return expected results.
3. Create and retrieve a GitHub repository connection.
4. Create and retrieve a Loki log source connection.
5. Request a repository sync and receive a queued job ID.
6. Confirm a `repo.sync.requested` message is sent to SQS or the mocked queue adapter.
7. Manually create an incident through the API.
8. Confirm an `incident_analysis` job is created.
9. Confirm an `incident.analysis.requested` message is sent to SQS or the mocked queue adapter.
10. Retrieve incident and job state through API calls.
11. Run the Phase 2 backend test suite successfully.

## Recommended First Implementation Order

1. Backend skeleton and config.
2. SQLite database setup.
3. Runtime directory setup.
4. Health/readiness/version endpoints.
5. Database models and schemas.
6. Connection APIs.
7. Queue adapter.
8. Job service.
9. Repo sync job endpoint.
10. Manual incident trigger endpoint.
11. Incident/job read endpoints.
12. Tests and documentation.
