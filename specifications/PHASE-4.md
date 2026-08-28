# Phase 4: Grafana Cloud Loki Integration And Incident Detection

## Objective

Connect the AI-Ops backend to the existing Grafana Cloud Loki endpoint and prove that Loki log streams from an application can create tracked incident records.

Phase 1 created a controlled demo order service that emits structured JSON logs and can intentionally trigger realistic errors. Phase 2 created the local FastAPI backend control plane with SQLite persistence, Loki connection records, incident records, job records, and queue contracts. Phase 3 added local repository sync, immutable repository snapshots, and safe repository inspection utilities.

Phase 4 connects the already verified Loki log source to the incident model.

The backend should be able to query the configured Loki-compatible endpoint for bounded time windows, normalize matching log entries from arbitrary applications, fingerprint repeated problems, create or update incident records, persist the raw log evidence, and enqueue the existing `incident.analysis.requested` job for later Phase 5 analysis.

This phase does not implement agent root-cause analysis, Slack delivery, ticket creation, Flutter UI, AWS deployment, Grafana alert webhooks, or production alert routing. Those are later phases.

## Why This Phase Exists

The final system depends on a reliable path from production-like logs to incident state. Before an agent can inspect code and explain a failure, the backend needs to reliably answer:

- Which logs indicate an incident?
- Which service and environment produced the logs?
- Which repository snapshot should later be used for analysis?
- Is this a new incident or another occurrence of an existing incident?
- Which raw log records should be attached as evidence?
- Has an asynchronous analysis job been queued?

Phase 4 establishes the incident detection loop using Loki query APIs, polling, and manual trigger flows.

## Target Local Architecture

```text
Demo order service
  -> structured JSON log file
      -> local log shipper
          -> Grafana Cloud Loki
              -> FastAPI backend Loki query client
                  -> normalize logs
                  -> fingerprint incident
                  -> create/update incident
                  -> write runtime/incidents/{incident_id}/logs.json
                  -> queue incident.analysis.requested
```

The local backend continues to run with:

- FastAPI through `uvicorn`.
- SQLite under `backend/runtime/backend.sqlite3`.
- `QUEUE_MODE=local` available for development without real SQS.
- Repository snapshots under `backend/runtime/repos`.
- Incident artifacts under `backend/runtime/incidents`.

## Expected Outcome

For validation, injecting an intentional error in `demo_order_service/` produces a log in Grafana Cloud Loki through the existing Alloy setup. The backend can query that log, create or update an incident, store the raw evidence, and queue an `incident_analysis` job. The implementation should not depend on the demo service's exact JSON schema, labels, or error categories.

At the end of this phase, the incident may still contain only detection-level context. Detailed root-cause analysis comes in Phase 5.

## Current Backend Starting Point

The backend already has useful Phase 4 foundations:

- `LogSourceConnection` stores Loki-compatible connection records.
- `Incident` stores service, environment, severity, status, fingerprint, timestamps, occurrence count, log source ID, repository ID, and summary.
- `Job` stores queued asynchronous work.
- Queue message contract already includes `incident.analysis.requested`.
- Manual incident trigger currently creates a placeholder incident and queues analysis without querying Loki.
- Repository snapshots can already be synced and inspected safely for later agent use.

Phase 4 should build on these contracts instead of replacing them.

## Scope

### In Scope

- Use the existing Grafana Cloud Loki endpoint for development.
- Verify the existing demo order service Alloy setup is present and usable.
- Document how the backend should query the same Loki endpoint that Alloy writes to.
- Add backend configuration for Loki query behavior.
- Implement a Loki query client.
- Support bounded range queries with explicit start and end timestamps.
- Parse and normalize Loki log entries across JSON, logfmt-style, and plain-text logs where practical.
- Add manual incident trigger using Loki query parameters.
- Add local polling-based incident detection.
- Add deterministic incident fingerprinting.
- Deduplicate repeated matching errors by fingerprint.
- Create new incident records for new fingerprints.
- Update existing incidents for repeated fingerprints.
- Store raw log evidence under `runtime/incidents/{incident_id}/logs.json`.
- Queue an `incident.analysis.requested` job for new incidents and for meaningful repeated incidents if configured.
- Add focused local tests with mocked Loki responses.
- Update backend documentation with Grafana Cloud Loki query setup and validation steps.

### Out Of Scope

- LLM or agent analysis.
- Repository-aware root-cause generation.
- Slack notifications.
- Ticket creation.
- Flutter dashboard UI.
- AWS Lambda/API Gateway deployment.
- AWS AgentCore runtime.
- Production Grafana alert webhook ingestion.
- EventBridge or production alert routing.
- Standing up a separate local Loki instance unless Grafana Cloud access becomes unavailable.
- Multi-service correlation.
- Long-term suppression policy beyond simple deduplication.
- OAuth or managed secret storage.

## Grafana Cloud Loki Assumptions

Use the existing Grafana Cloud Loki setup for Phase 4 validation. Phase 1 already established log shipping through Grafana Alloy, and the current repository contains the Alloy configuration and runner under:

```text
demo_order_service/observability/alloy/
```

The current Alloy setup is:

- `demo-order-service.alloy` tails the demo service JSON log file.
- `run-alloy.ps1` loads `observability/alloy/.env`.
- `.env` must provide `GRAFANA_LOKI_URL`, `GRAFANA_LOKI_USERNAME`, `GRAFANA_LOKI_TOKEN`, and `DEMO_ORDER_SERVICE_LOG_PATH`.
- Alloy writes to the configured Grafana Cloud Loki push endpoint.

For backend querying, configure a Loki connection using the Grafana Cloud Loki query base URL, not the push URL.

If Alloy writes to:

```text
https://logs-prod-000.grafana.net/loki/api/v1/push
```

then the backend Loki connection `base_url` should be:

```text
https://logs-prod-000.grafana.net
```

The Loki client will call:

```text
{base_url}/loki/api/v1/query_range
```

The demo order service should continue writing structured JSON logs to:

```text
demo_order_service/backend/logs/demo-order-service.log
```

The existing Alloy shipper sends those logs to Grafana Cloud Loki with useful labels. For the demo app, labels include:

```text
service="demo-order-service"
environment="local"
app="ai-ops-demo"
level="ERROR"
```

For other applications, label names may differ. The backend must not hardcode `service`, `environment`, `app`, `level`, or `error_category` as required Loki labels.

High-cardinality fields such as request IDs, trace IDs, entity IDs, user IDs, and exception details should remain in the log body when possible, not Loki labels.

The backend must not read credentials from `demo_order_service/observability/alloy/.env` directly. Query credentials should be provided to the backend through its own `.env` or process environment, for example:

```text
LOKI_USERNAME=...
LOKI_TOKEN=...
```

## Loki Query Requirements

Add a small backend client for Loki range queries.

Suggested module:

```text
backend/app/logs/
  __init__.py
  loki_client.py
  normalization.py
  fingerprinting.py
```

The Loki client should:

- Use the configured `base_url` from `LogSourceConnection`.
- Call Loki's query range API.
- Support Grafana Cloud basic auth through backend environment credentials.
- Accept query, start time, end time, and result limit.
- Enforce bounded time windows.
- Use explicit request timeouts.
- Return structured records independent of Loki's raw response shape.
- Surface clear errors for connection failures, invalid responses, and query failures.

Recommended endpoint:

```text
GET {base_url}/loki/api/v1/query_range
```

Recommended query parameters:

```text
query={service="demo-order-service", environment="local"}
start={nanoseconds_since_epoch}
end={nanoseconds_since_epoch}
limit=100
direction=BACKWARD
```

Exact LogQL must be caller/configuration supplied and can vary per application. Queries should remain bounded and deterministic. Detection should treat the query result as the candidate incident set instead of assuming a fixed `level="ERROR"` label exists.

## Normalized Log Record

Normalize Loki results into a backend-owned shape before incident detection. The shape should preserve raw labels and raw log text while extracting common fields on a best-effort basis.

Recommended shape:

```json
{
  "timestamp": "2026-08-06T00:00:00Z",
  "labels": {
    "service": "demo-order-service",
    "environment": "local"
  },
  "body": "raw log line as returned by Loki",
  "message": "best-effort human-readable message",
  "service": "best-effort service name or null",
  "environment": "best-effort environment name or null",
  "severity_text": "ERROR|WARN|INFO|unknown",
  "severity_number": null,
  "event_name": "best-effort event or logger name",
  "error_category": "optional application-specific category",
  "error_type": "optional exception or error type",
  "error_message": "optional extracted error message",
  "trace_id": "optional trace ID",
  "span_id": "optional span ID",
  "request_id": "optional request ID",
  "attributes": {},
  "raw": {
    "labels": {},
    "value": []
  }
}
```

The normalizer should tolerate partial logs. Missing fields must not crash detection. Logs that cannot be parsed as JSON should still be retained as raw evidence and may still create incidents using labels, severity keywords, and raw message text.

## Detection Rules

Phase 4 detection should be generic and query-driven. The system should not assume one application's logging schema.

- Treat the caller/configured LogQL query as the primary selection mechanism.
- Support optional service and environment hints, but do not require those exact field or label names.
- Detect records with extracted severe levels such as `ERROR`, `FATAL`, `CRITICAL`, `panic`, or `exception` when level information is available.
- Support plain-text fallback matching for common failure terms such as `error`, `exception`, `failed`, `failure`, `timeout`, `panic`, `fatal`, and `critical`.
- Prefer structured fields when present, but do not require `error_category`, `error_type`, or `level`.
- Keep all original labels and log body text in evidence so Phase 5 can reason over source-specific formats.
- Use a bounded time range for every query.
- Limit the number of logs processed in one run.

Detection should support two modes:

- `query_only`: every returned log record is considered incident evidence. This is useful when the LogQL query already filters to errors.
- `query_plus_heuristics`: returned records are filtered by generic severity and failure heuristics.

Recommended default is `query_only` for manual detection requests and `query_plus_heuristics` for broad polling queries.

Known demo-service error categories are test fixtures only. They can be used for local validation, but production logic must also work when those fields are absent.

Severity should be inferred defensively:

- Use explicit fields such as `severity`, `level`, `levelname`, `status`, `priority`, or OpenTelemetry severity fields when available.
- Fall back to Loki labels with similar names.
- Fall back to raw message heuristics.
- Default to `medium` when the log appears failure-related but severity is unclear.

Demo-specific severity mappings may be used in tests, but they should be implemented as optional configuration, not hardcoded core behavior.

## Incident Fingerprinting

Add deterministic fingerprinting so repeated polling does not create duplicate incidents for the same underlying failure.

Recommended fingerprint inputs:

- stable identity labels, selected from configured or discovered labels such as service, namespace, app, job, container, pod, host, environment, cluster, or deployment
- extracted severity or event name, when stable
- error category or error type, when present
- endpoint, route, dependency, logger, source file, or component, when present
- normalized message template or compacted raw message text, with volatile IDs removed where practical

The fingerprint should not include:

- timestamp
- request ID
- trace ID
- user ID
- order ID
- product ID
- pod restart suffixes or container instance IDs where recognizable
- full stack trace

Recommended implementation:

```text
sha256(stable_source_identity|event_or_error_type|component_or_route|normalized_message_template)
```

If stable source identity cannot be determined, use the Loki stream labels as a sorted key after removing known volatile labels. If the message cannot be templated, normalize obvious volatile values such as UUIDs, long numbers, hex IDs, timestamps, IP addresses, URLs with query strings, and quoted IDs before hashing.

On detection:

- If no incident exists for the fingerprint, create one.
- If an incident exists, update `last_seen_at`, increment `occurrence_count`, update summary if useful, and append or replace evidence according to evidence retention limits.
- Preserve `first_seen_at` from the original incident.

## Incident Evidence Storage

Store raw and normalized log evidence separately from repository snapshots.

Expected layout:

```text
runtime/
  incidents/
    {incident_id}/
      logs.json
```

Recommended `logs.json` shape:

```json
{
  "incident_id": "string",
  "fingerprint": "string",
  "source": {
    "provider": "loki",
    "log_connection_id": "string",
    "query": "{service=\"demo-order-service\", environment=\"local\"}",
    "start": "2026-08-06T00:00:00Z",
    "end": "2026-08-06T00:05:00Z"
  },
  "records": []
}
```

Apply evidence limits so a repeated incident cannot grow unbounded. A practical first limit is the latest 100 matching log records per incident.

## Manual Trigger Behavior

The existing endpoint:

```text
POST /api/v1/incidents/manual-trigger
```

currently creates a placeholder incident directly. In Phase 4 it should support a Loki-backed mode while remaining useful for debugging.

Recommended request additions:

```json
{
  "repository_connection_id": "uuid",
  "log_connection_id": "uuid",
  "query": "{service=\"demo-order-service\", environment=\"local\"}",
  "start": "2026-08-06T00:00:00Z",
  "end": "2026-08-06T00:05:00Z",
  "limit": 100,
  "detection_mode": "query_plus_heuristics"
}
```

Suggested behavior:

- If `query`, `start`, and `end` are provided with a Loki connection, query Loki and detect incidents from the returned logs.
- If Loki query parameters are not provided, preserve the existing placeholder manual incident behavior for tests and debugging.
- Return created or updated incident IDs and queued job IDs.

If preserving the exact existing endpoint schema becomes awkward, add a dedicated Loki detection endpoint instead:

```text
POST /api/v1/incidents/detect/loki
```

This endpoint can be the clearer Phase 4 entry point, while `/manual-trigger` remains backward-compatible.

## Polling-Based Detection

Add a local polling worker or command for development.

Suggested worker:

```text
backend/app/workers/loki_poll_worker.py
```

Suggested usage:

```powershell
.venv\Scripts\python.exe -m app.workers.loki_poll_worker --log-connection-id {log_connection_id} --repository-connection-id {repo_id} --lookback-minutes 5
```

The first version can process one polling run and exit. A loop mode can be added if useful:

```powershell
.venv\Scripts\python.exe -m app.workers.loki_poll_worker --log-connection-id {log_connection_id} --repository-connection-id {repo_id} --lookback-minutes 5 --interval-seconds 60 --loop
```

Polling behavior:

1. Resolve the Loki connection.
2. Build a bounded query window.
3. Query Loki for candidate logs.
4. Normalize log records.
5. Group records by fingerprint.
6. Create or update incidents.
7. Store log evidence.
8. Queue analysis jobs.
9. Print a concise local summary.

## Queue Behavior

For every newly created incident, enqueue an `incident.analysis.requested` message using the existing queue contract.

In `QUEUE_MODE=local`, the backend should continue creating queued jobs and local message IDs without requiring real AWS SQS.

For repeated incidents, the first implementation may choose either:

- update the incident without queuing another analysis job, or
- queue a new analysis job only when the incident status allows re-analysis.

Prefer avoiding repeated analysis jobs during polling unless there is a clear reason to re-run analysis. This can be controlled by a simple flag later.

## Error Handling

Handle these cases clearly:

- Loki connection does not exist.
- Repository connection does not exist when one is required.
- Loki base URL is invalid.
- Loki is unreachable.
- Loki query times out.
- Loki returns a non-2xx response.
- Loki returns malformed JSON.
- Query window is missing or too large.
- No matching logs are found.
- Logs are malformed or missing expected fields.
- Evidence file write fails.
- Queue send fails after incident creation.

Failure behavior:

- Do not create incidents from empty results.
- Do not crash polling on one malformed log.
- Store useful error messages on failed jobs where jobs exist.
- Return clear HTTP errors for API-triggered detection failures.
- Keep duplicate detection idempotent across repeated polling windows.

## Configuration Requirements

Add configuration values only where they are needed. Suggested backend `.env.example` additions:

```text
LOKI_USERNAME=
LOKI_TOKEN=
LOKI_QUERY_TIMEOUT_SECONDS=10
LOKI_MAX_QUERY_WINDOW_MINUTES=15
LOKI_DEFAULT_LOOKBACK_MINUTES=5
LOKI_DEFAULT_LIMIT=100
INCIDENT_EVIDENCE_MAX_RECORDS=100
```

Do not store Loki credentials in code. Query credentials belong in the backend `.env` or process environment, not in database rows or committed files.

## Suggested Backend Structure

Recommended additions:

```text
backend/app/
  logs/
    __init__.py
    loki_client.py
    normalization.py
    fingerprinting.py
  services/
    incident_detection_service.py
    incident_evidence_service.py
  workers/
    loki_poll_worker.py
  schemas/
    incident_detection.py
```

Recommended tests:

```text
backend/tests/
  test_loki_client.py
  test_log_normalization.py
  test_incident_fingerprinting.py
  test_incident_detection_service.py
  test_incident_evidence_service.py
  test_loki_detection_api.py
  test_loki_poll_worker.py
```

Keep routes thin. Loki querying, fingerprinting, incident mutation, evidence writes, and queueing should live in services.

## API Expectations

Required existing APIs should continue to work:

- `POST /api/v1/connections/loki`
- `GET /api/v1/connections/loki`
- `GET /api/v1/connections/loki/{connection_id}`
- `POST /api/v1/incidents/manual-trigger`
- `GET /api/v1/incidents`
- `GET /api/v1/incidents/{incident_id}`
- `GET /api/v1/jobs/{job_id}`

Recommended new API:

```text
POST /api/v1/incidents/detect/loki
```

Example request:

```json
{
  "log_connection_id": "uuid",
  "repository_connection_id": "uuid",
  "query": "{service=\"demo-order-service\", environment=\"local\"}",
  "start": "2026-08-06T00:00:00Z",
  "end": "2026-08-06T00:05:00Z",
  "limit": 100,
  "detection_mode": "query_plus_heuristics"
}
```

Example response:

```json
{
  "created_incident_ids": ["uuid"],
  "updated_incident_ids": ["uuid"],
  "analysis_job_ids": ["uuid"],
  "matched_log_count": 3,
  "fingerprint_count": 1
}
```

## Testing Requirements

Automated tests should not require a live Loki instance.

Use mocked Loki HTTP responses or a fake Loki client for normal tests.

Recommended tests:

- Loki client builds a query range request with expected parameters.
- Loki client parses stream results into raw log records.
- Loki client handles non-2xx responses cleanly.
- Loki client handles malformed responses cleanly.
- Normalizer parses structured JSON logs.
- Normalizer preserves raw evidence for plain-text and malformed logs.
- Normalizer extracts useful fields from labels when the log body lacks structured fields.
- Generic heuristics can detect failure-like plain-text logs when configured.
- Fingerprinting is stable for repeated equivalent errors.
- Fingerprinting ignores timestamps, request IDs, trace IDs, and entity IDs.
- Fingerprinting uses sorted Loki labels as fallback identity without depending on specific label names.
- Detection creates a new incident for a new fingerprint.
- Detection updates an existing incident for a repeated fingerprint.
- Detection increments `occurrence_count`.
- Detection preserves `first_seen_at` and updates `last_seen_at`.
- Detection writes `runtime/incidents/{incident_id}/logs.json`.
- Evidence storage enforces record limits.
- Detection queues one `incident_analysis` job for a new incident.
- Queue failure marks the related job failed and returns a clear API error.
- Empty Loki results do not create incidents.
- Manual placeholder incident trigger remains backward-compatible.
- Poll worker can run one detection cycle with a fake Loki client.

Live Loki validation can be documented as a manual smoke test.

## Documentation Requirements

Update backend documentation after implementation.

Documentation should include:

- How the existing Grafana Cloud Loki Alloy setup is configured.
- How to create a backend Loki connection from the Grafana Cloud query base URL.
- How to provide backend Loki query credentials through `.env`.
- How to create a Loki connection record.
- How to run a generic bounded detection query.
- How to inject a demo error for local validation.
- How to run a bounded manual Loki detection request.
- How to run the local polling worker.
- Where incident log evidence is stored.
- How deduplication works.
- How to run tests.
- Current limitations and Phase 5 handoff notes.

## Clear Task List

### 1. Review Existing Contracts

- Confirm current `LogSourceConnection` fields and schemas.
- Confirm current `Incident` fields are sufficient for Phase 4.
- Confirm existing queue message contract for `incident.analysis.requested`.
- Confirm manual incident trigger behavior that must remain compatible.
- Confirm runtime incident directory helper behavior.

### 2. Verify Grafana Cloud Loki Development Setup

- Confirm `demo_order_service/observability/alloy/demo-order-service.alloy` ships logs to Grafana Cloud Loki.
- Confirm `demo_order_service/observability/alloy/run-alloy.ps1 -CheckOnly` loads the required `.env` values.
- Document that Phase 4 uses the existing Grafana Cloud Loki endpoint instead of a separate local Loki instance.
- Document the backend query base URL derived from the Alloy push URL.
- Configure backend query credentials through backend `.env` values.
- Ensure demo labels are useful, but keep backend logic independent of specific label names.
- Add verification queries for demo-service errors and one generic plain-text/logfmt-style sample if practical.

### 3. Add Loki Query Configuration

- Add query timeout, default lookback, max query window, default result limit, and evidence limit settings.
- Update `.env.example` if new settings are introduced.
- Validate query windows before calling Loki.

### 4. Implement Loki Query Client

- Add a small client for `/loki/api/v1/query_range`.
- Add optional basic auth using `LOKI_USERNAME` and `LOKI_TOKEN`.
- Support query, start, end, limit, direction, and timeout.
- Convert Python datetimes to Loki-compatible timestamps.
- Parse Loki stream results.
- Raise clear typed errors for unreachable Loki, bad status codes, timeouts, and malformed responses.

### 5. Implement Log Normalization

- Parse JSON log lines from Loki when possible.
- Add best-effort support for plain text and simple key-value/logfmt-style bodies.
- Merge Loki labels and parsed body fields into a normalized log record.
- Extract service, environment, severity, message, event name, error category, error type, error message, component, endpoint, dependency, request ID, trace ID, and span ID where available.
- Preserve unknown fields under `attributes`.
- Preserve raw records for evidence.
- Tolerate malformed or partial logs.

### 6. Implement Incident Fingerprinting

- Add deterministic fingerprint generation.
- Exclude volatile fields such as timestamp, request ID, trace ID, user ID, entity IDs, instance IDs, and stack trace.
- Normalize messages enough to avoid duplicate incidents caused by changing IDs, URLs, timestamps, UUIDs, or long numeric values.
- Use configured stable labels when provided and sorted non-volatile Loki labels as a fallback.
- Add tests for fingerprint stability across JSON, plain-text, and differently labeled logs.

### 7. Implement Incident Evidence Storage

- Add a service for writing `runtime/incidents/{incident_id}/logs.json`.
- Include source query metadata and normalized records.
- Enforce a maximum number of retained evidence records.
- Ensure writes stay under the incident runtime directory.

### 8. Implement Incident Detection Service

- Query Loki through the client.
- Normalize returned records.
- Apply `query_only` or `query_plus_heuristics` detection mode.
- Filter to relevant failure-like logs only when the selected mode requires it.
- Group logs by fingerprint.
- Create new incidents for new fingerprints.
- Update existing incidents for repeated fingerprints.
- Infer severity from common fields, labels, or generic message heuristics.
- Set `first_seen_at`, `last_seen_at`, `occurrence_count`, `source_log_connection_id`, `repository_connection_id`, and summary.
- Store log evidence.
- Create and queue `incident_analysis` jobs for new incidents.

### 9. Add Loki Detection API

- Add `POST /api/v1/incidents/detect/loki` or extend `/manual-trigger` with Loki query mode.
- Validate referenced Loki and repository connections.
- Return created incident IDs, updated incident IDs, queued job IDs, matched log count, and fingerprint count.
- Preserve existing manual placeholder incident trigger behavior.

### 10. Add Local Poll Worker

- Add a one-shot worker command for polling a bounded lookback window.
- Optionally add loop mode with an interval.
- Use the same detection service as the API.
- Print a concise summary of created, updated, and queued items.
- Keep tests independent of a live Loki service.

### 11. Add Tests

- Add unit tests for Loki client behavior with mocked responses.
- Add unit tests for normalization and fingerprinting.
- Add service tests for create/update/deduplication behavior.
- Add evidence file tests.
- Add API tests for Loki detection.
- Add worker tests for one polling cycle.
- Confirm existing Phase 2 and Phase 3 tests still pass.

### 12. Update Documentation

- Update `backend/README.md`.
- Include existing Grafana Cloud Loki and Alloy setup references.
- Include backend query credential setup.
- Include API examples for Loki detection.
- Include poll worker examples.
- Include deduplication and evidence storage details.
- Include troubleshooting notes for missing logs.

### 13. Verify Locally

- Start the demo order service.
- Start the existing Alloy log shipper.
- Trigger a known demo error.
- Confirm the log appears in Grafana Cloud Loki.
- Create or use a Loki connection in the backend.
- Confirm the Loki connection uses the query base URL, not the Alloy push URL.
- Run a manual Loki detection request.
- Confirm an incident is created.
- Confirm detection does not require a demo-specific `error_category`.
- Confirm `runtime/incidents/{incident_id}/logs.json` exists.
- Confirm repeated detection updates the same incident.
- Confirm an `incident_analysis` job is queued.
- Run the backend test suite.

## Acceptance Criteria

Phase 4 is complete when:

- The existing Grafana Cloud Loki endpoint is documented and usable for development.
- Demo order service logs flow into Grafana Cloud Loki through the existing Alloy setup.
- The backend can query Loki with bounded time windows.
- Loki responses are normalized into structured records while preserving raw labels and raw body text.
- Detection works from caller-supplied LogQL without requiring a fixed log schema.
- Structured JSON logs, partial logs, and plain-text failure logs can all be retained as evidence.
- Known demo-service errors create incidents as local validation fixtures, not as special-case production logic.
- Repeated matching logs deduplicate by fingerprint.
- Existing incidents update `last_seen_at` and `occurrence_count`.
- Raw log evidence is stored under `runtime/incidents/{incident_id}/logs.json`.
- New incidents enqueue `incident.analysis.requested` jobs.
- `QUEUE_MODE=local` works without real AWS SQS.
- Automated tests pass without live Loki, live AWS, or Grafana Cloud credentials.
- Backend documentation explains Grafana Cloud setup, detection, polling, evidence files, and limitations.

## Phase 5 Handoff

After Phase 4, Phase 5 can assume:

- Incidents are created from real Loki logs.
- Each incident has raw log evidence available on disk.
- Incidents reference a repository connection when provided.
- Repository snapshots can be synced separately through Phase 3 functionality.
- An `incident_analysis` job is queued for local agent processing.

Phase 5 should then implement the local agent runtime that reads the stored log evidence, inspects the repository snapshot through guarded tools, and produces structured root-cause analysis.
