# AI-Ops Incident Automation Project Roadmap

## Project Intent

This project builds an AI-assisted incident automation system for application operations. The system connects to a GitHub repository and a Loki-compatible log source, detects production-like errors, uses an agent to inspect the related codebase, and produces structured incident analysis that can be surfaced in Slack, a ticketing platform, and a desktop web dashboard.

The target product experience is:

- A user signs in through a browser-friendly authentication provider such as Clerk.
- A user configures a repository connection from the UI.
- A user configures a Loki/Grafana log source from the UI.
- A user configures Slack and ticketing delivery from the UI.
- The backend keeps repository context available for analysis.
- Errors from the log source trigger an incident workflow.
- An agent receives the relevant logs, navigates the repository, gathers evidence, and returns a structured analysis.
- Slack notifications and tickets are created automatically.
- The Nuxt dashboard shows incident state, summaries, severity, links, and operational metrics in a desktop browser.

The intended final architecture is a browser-based, serverless, and managed-agent system:

```text
Nuxt/Vue TypeScript static dashboard on Cloudflare Pages
  -> API Gateway
      -> FastAPI backend wrapped with Mangum and deployed on AWS Lambda
          -> Clerk-backed user authentication and backend authorization checks
          -> SQLite locally, managed database later
          -> SQS for asynchronous jobs
          -> tenant/project-scoped GitHub connection and repo sync endpoints
          -> tenant/project-scoped Loki connection and incident trigger endpoints
          -> tenant/project-scoped Slack and ticketing integration endpoints
          -> Incident dashboard APIs
              -> AWS AgentCore runtime
                  -> repository workspace mounted from Amazon EFS or S3 Files
                  -> guarded tools for code navigation and analysis
                  -> structured incident output
```

## Current Project Status

Phase 1, Phase 2, Phase 3, Phase 4, Phase 5, Phase 6, Phase 7, Phase 8, and Phase 8.1 are complete.

The project has a controlled demo application at `demo_order_service/`. The demo app can emit normal logs and intentionally injected error messages. These logs are already shipped through Grafana Alloy to Grafana Cloud Loki, which gives the project a stable and repeatable incident signal for development and testing.

The project also now has a backend control plane under `ai-ops-incident-automation-app/backend/`. The backend runs locally with FastAPI, uses SQLite for persistence, creates required runtime directories, defines the core database models, exposes connection/job/incident/delivery APIs, includes queue adapters with typed message contracts, syncs repositories into local snapshots, safely inspects repository snapshots, queries Grafana Cloud Loki, detects incidents from Loki logs, stores raw log evidence, deduplicates incidents by fingerprint, queues analysis jobs for new incidents, processes those jobs through a local PydanticAI agent runtime, and delivers completed analysis output through retry-safe Slack and ticket flows.

The completed Phase 6-8.1 milestone added fake/test delivery adapters, real development Slack delivery, GitHub Issues ticket creation, durable delivery records, idempotency, worker/API delivery entry points, dashboard-ready delivery state on incident responses, a polished Nuxt/Vue TypeScript desktop dashboard for local workflow testing, automatic repository commit watching, and continuous local repository sync worker support. The system has been manually validated against a real development Slack channel and a real GitHub issue target.

The next priority is Phase 9: add authentication, tenancy, and backend-owned UI-driven integration authorization before the backend is deployed remotely.

Local development should continue proving the full behavior using:

- FastAPI running with `uvicorn`.
- SQLite as the local database.
- SQS as the production-like queue, with `QUEUE_MODE=local` available for local development without AWS access.
- Local filesystem storage under `ai-ops-incident-automation-app/backend/runtime` for cloned repositories and analysis workspaces.
- Grafana Cloud Loki for log ingestion and querying, with the backend kept compatible with other Loki endpoints later.
- A local agent runtime behind the same interface that will later call AWS AgentCore.
- Fake/test adapters plus development-mode Slack and ticketing endpoints during local integration work.
- Nuxt/Vue TypeScript desktop dashboard served locally during development and later statically from Cloudflare Pages.

## Architecture Principles

- Keep FastAPI as the control plane. It should own configuration, API endpoints, job creation, status, persistence, and integration calls.
- Keep analysis work asynchronous. Repository cloning, code indexing, log analysis, and agent runs should not happen inside normal request/response paths.
- Use SQS for job handoff early so the local architecture resembles production.
- Keep the agent behind a small runtime interface so local and AWS AgentCore execution can be swapped without changing core backend behavior.
- Treat repository workspaces as immutable snapshots by commit where possible.
- Store secrets outside application code. Use `.env` locally and AWS Secrets Manager in deployment.
- Keep UI-driven authorization backend-owned. The frontend may initiate connection setup, but the backend must own OAuth callbacks, token exchange, token validation, encrypted storage or Secrets Manager references, revocation, and authorization checks.
- Add user authentication and tenant/project scoping before exposing credential-management APIs or a remotely reachable backend.
- Force structured agent output with citations to logs and code files.
- Build analysis-only first. Automated remediation or PR generation can come later after the root-cause workflow is reliable.

## Target System Components

- Demo order service in `demo_order_service/`.
- Loki-compatible log source, using the already verified Grafana Cloud Loki setup first and keeping local/self-hosted Loki possible later.
- FastAPI backend.
- Clerk or another browser-friendly authentication provider.
- Mangum wrapper for Lambda deployment.
- SQLite for local development.
- Managed database later, likely PostgreSQL or another AWS-managed option.
- SQS for asynchronous queueing.
- Repository storage:
  - Local filesystem during development.
  - Amazon EFS or S3 Files for AWS AgentCore access later.
  - S3 for durable snapshots and artifacts if needed.
- Agent runtime abstraction:
  - `LocalAgentRuntime` during development.
  - `AWSAgentCoreRuntime` during deployment.
- Slack integration.
- Ticketing integration.
- Nuxt/Vue TypeScript desktop web frontend.
- Cloudflare Pages static frontend hosting.
- Incident dashboard APIs.
- Optional observability for LLM and agent traces.

## Phase 1: Demo Test Repository And Production-Like Logs

**Status: Complete**

Create a controlled test application that can reliably produce realistic logs and known error scenarios.

### Goals

- Build a FastAPI demo order service with realistic production-like structure.
- Model normal business flows for users, products, orders, simulated payments, and background reconciliation.
- Emit structured JSON logs to stdout and to a local log file.
- Include request and trace correlation in logs.
- Define and implement canonical error categories:
  - Runtime exception.
  - Database connection failure.
  - Database slow query.
  - Validation error.
  - Inventory mismatch.
  - Payment timeout.
  - Payment declined.
  - Configuration error.
  - Background job failure.
- Add explicit `/test/errors/*` endpoints for controlled failure injection.
- Add a Python traffic generator that can produce finite or continuous mixes of normal and error traffic.
- Add a lightweight React/Vite control UI for manual normal-flow and error-flow testing.
- Configure Grafana Alloy to tail the local structured log file and ship logs to Grafana Cloud Loki.
- Verify that logs are visible and queryable in Grafana Cloud Explore.

### Expected Outcome

The test app runs locally, but its logs are available through Grafana Cloud Loki. This becomes the stable test source for later backend and RAG work.

### Notes

Grafana Cloud Loki is the selected Phase 1 and Phase 4 logging destination. Grafana Alloy is used locally to ship logs from `demo_order_service/backend/logs/demo-order-service.log` to Grafana Cloud Loki. The synthetic log generation approach is based on controlled failure injection through real application code paths, not merely fake log lines.

### Completed Outcome

Phase 1 produced a runnable local demo order service with normal API flows, structured JSON logging, controlled error injection endpoints, a background reconciliation job, a continuous traffic generator, a manual React/Vite control UI, and Grafana Alloy log shipping.

Logs from the local demo service have been verified in Grafana Cloud Loki through Grafana Explore. The project is now ready to move into Phase 2, where the repository knowledge base, RAG evaluation, log retrieval, and AI-assisted root cause analysis can be built against this stable test signal.

## Phase 2: Local Backend Control Plane

**Status: Complete**

Build the backend locally without AWS deployment. This phase establishes the API shape, persistence model, job model, and local execution flow.

### Goals

- Create the main FastAPI backend.
- Run it locally with `uvicorn`.
- Add SQLite persistence for local development.
- Define data models for:
  - repository connections
  - log source connections
  - incident records
  - job records
  - agent run records
  - Slack/ticket delivery records
- Add SQS-backed queueing for asynchronous work.
- Add a local filesystem workspace for repositories and incident artifacts.
- Add a clean configuration layer using `.env`.
- Add health, readiness, and version endpoints.

### Local Runtime Shape

```text
Nuxt dashboard or API client
  -> local FastAPI backend on localhost
      -> SQLite
      -> SQS queue
      -> local runtime/repos
      -> local runtime/incidents
```

### Required Backend Endpoints

- `POST /api/v1/connections/github`
- `GET /api/v1/connections/github`
- `GET /api/v1/connections/github/{connection_id}`
- `POST /api/v1/connections/loki`
- `GET /api/v1/connections/loki`
- `GET /api/v1/connections/loki/{connection_id}`
- `POST /api/v1/repos/{repo_id}/sync`
- `GET /api/v1/repos/{repo_id}/sync-jobs/{job_id}`
- `POST /api/v1/incidents/manual-trigger`
- `GET /api/v1/incidents`
- `GET /api/v1/incidents/{incident_id}`
- `GET /api/v1/jobs/{job_id}`

### Expected Outcome

The backend can run locally, store configuration in SQLite, enqueue work through SQS, and track repository sync or incident jobs through API calls.

### Completed Outcome

Phase 2 produced a dedicated backend in `ai-ops-incident-automation-app/backend/` with:

- FastAPI application skeleton and local `uvicorn` run path.
- Environment-based configuration through `.env`.
- Runtime directory management for `runtime/repos`, `runtime/incidents`, and `runtime/tmp`.
- SQLite database initialization at `runtime/backend.sqlite3`.
- SQLAlchemy models for repository connections, log source connections, jobs, incidents, agent runs, and delivery records.
- Pydantic schemas for common responses, connections, jobs, and incidents.
- GitHub and Loki connection create/list/detail APIs.
- SQS adapter and typed queue messages for `repo.sync.requested` and `incident.analysis.requested`.
- Job service for queued job creation, status transitions, and SQS message ID storage.
- Repository sync job API that queues sync work without cloning yet.
- Manual incident trigger API that creates incidents and queues analysis work without Loki querying or agent execution.
- Incident list/detail APIs and job detail API.
- Local usage documentation in `ai-ops-incident-automation-app/backend/README.md`.
- Backend test suite in `ai-ops-incident-automation-app/backend/tests/`.

Verification:

```text
11 passed in 0.47s
```

## Phase 3: Local Repository Sync And Workspace Management

**Status: Complete**

Build the repository connection and local clone flow. This phase replaces the future EFS mount with a local directory while preserving the same workspace contract.

### Goals

- Connect to a GitHub repository.
- Clone or fetch the repository into a local workspace.
- Store repo metadata:
  - owner
  - repo name
  - branch
  - commit SHA
  - local path
  - sync status
  - last sync time
- Create immutable commit-based snapshots where practical.
- Keep writable analysis files separate from the repo snapshot.
- Add basic repository inspection tools:
  - list files
  - read file
  - search text
  - inspect package/config files
- Add guardrails around path traversal and workspace access.

### Local Filesystem Layout

```text
runtime/
  repos/
    {repo_id}/
      snapshots/
        {commit_sha}/
      current -> snapshots/{commit_sha}
  incidents/
    {incident_id}/
      logs.json
      analysis.json
      evidence.json
```

### Expected Outcome

The backend can sync the demo repository into a local workspace and expose safe code-navigation utilities for later agent use.

### Completed Outcome

Phase 3 produced a working local repository sync and inspection layer in `ai-ops-incident-automation-app/backend/` with:

- Local queue mode support so local development can create queued jobs without sending messages to a real SQS queue.
- Repository snapshot persistence through a `repository_snapshots` table and service layer.
- Local workspace management under `backend/runtime/repos/{repo_id}` with `work`, immutable `snapshots/{commit_sha}`, and `current` pointing to the latest synced snapshot.
- Git clone, fetch, branch checkout, commit resolution, and snapshot export behavior that excludes `.git` internals.
- A local repository sync worker that processes queued sync jobs and records job success or failure.
- Guardrails for path traversal, binary reads, file-size limits, and bounded search behavior.
- Repository inspection utilities for listing files, reading files, searching text, and inspecting project metadata/config files.
- Read-only repository inspection API endpoints under `/api/v1/repos/{repo_id}/snapshots/{snapshot_ref}`.
- A local Python testing notebook at `backend/local_testing.ipynb` for repository sync, inspection endpoints, SQLite inspection, and guarded local cleanup.
- Focused backend tests covering snapshot persistence, workspace paths, git client behavior, sync service behavior, local worker behavior, queue local mode, guardrails, inspection utilities, and inspection APIs.

Verification:

```text
101 passed
```

## Phase 4: Grafana Cloud Loki Integration And Incident Detection

**Status: Complete**

Connect the backend to the existing Grafana Cloud Loki endpoint and prove that application logs from `demo_order_service/` can create incident records.

### Goals

- Use the existing Grafana Cloud Loki endpoint for development testing.
- Verify the existing demo order service Grafana Alloy setup is present and usable.
- Add Loki connection configuration in the backend.
- Add a Loki query client.
- Support bounded time-window queries.
- Add a Loki-backed incident detection API while preserving the manual placeholder trigger.
- Add polling-based detection for local development.
- Add deduplication by incident fingerprint.
- Store the raw log evidence attached to each incident.

### Detection Strategy For Local Development

Use polling first because it is simple and testable:

```text
scheduled poll or manual trigger
  -> query Grafana Cloud Loki for candidate logs
  -> normalize log records
  -> fingerprint incident
  -> create or update incident
  -> enqueue analysis job
```

Later, production can use Grafana alert webhooks or EventBridge-style triggers.

### Expected Outcome

Injecting an intentional error in `demo_order_service/` produces logs in Grafana Cloud Loki through the existing Alloy setup, and the backend can turn those logs into a tracked incident.

### Completed Outcome

Phase 4 connected the backend to Grafana Cloud Loki and implemented the local incident detection loop:

- Backend Loki query configuration for credentials, bounded windows, timeouts, default limits, and evidence retention.
- A typed Loki query client for `/loki/api/v1/query_range` with Grafana Cloud basic auth, nanosecond timestamp conversion, response parsing, and clear failure errors.
- Generic log normalization for JSON, logfmt-style, and plain-text logs while preserving raw Loki labels and raw records.
- Deterministic incident fingerprinting that ignores volatile values such as timestamps, request IDs, trace IDs, UUIDs, long numeric IDs, IPs, and URL query strings.
- Incident evidence storage at `backend/runtime/incidents/{incident_id}/logs.json`.
- Incident detection service with `query_only` and `query_plus_heuristics` modes.
- Deduplication so repeated matching logs update existing incidents instead of creating duplicates.
- New `POST /api/v1/incidents/detect/loki` API for bounded Loki-backed detection.
- Local `app.workers.loki_poll_worker` for one-shot or looped polling during development.
- Local queue mode support so incident analysis jobs receive synthetic local queue message IDs without AWS SQS.
- `backend/local_testing.ipynb` workflow for repo connection, Loki connection, repo sync, manual sync processing, Loki probing, detection API calls, DB inspection, and evidence inspection.
- Focused tests for Loki client behavior, normalization, fingerprinting, detection service, evidence storage, detection API, polling worker, queue local mode, and previous Phase 2/3 behavior.

Verification:

```text
184 passed
```

Phase 4 intentionally does not perform root-cause analysis. Incidents contain detection-level fields and raw log evidence, which Phase 5 now consumes for structured analysis.

## Phase 5: Local Agent Runtime And Structured Analysis

**Status: Complete**

Build the first local agent analysis loop using the PydanticAI framework. The goal is not full autonomy; the goal is reliable, typed, evidence-backed incident analysis over Loki log evidence and read-only repository snapshots.

Phase 5 turns the Phase 4 detection output into root-cause analysis. The backend creates queued `incident_analysis` jobs, stores incidents in SQLite, stores raw evidence at `runtime/incidents/{incident_id}/logs.json`, and keeps synced repository snapshots under `runtime/repos/{repo_id}/snapshots/{commit_sha}`. The Phase 5 implementation consumes those existing artifacts without changing the detection flow.

### Goals

- Define the `AgentRuntime` interface.
- Implement `LocalAgentRuntime` backed by PydanticAI.
- Define Pydantic models for the agent input, evidence records, tool results, and required structured analysis output.
- Process queued `incident_analysis` jobs locally.
- Create an `AgentRun` record for each attempted analysis.
- Load and validate:
  - incident logs
  - incident metadata
  - repository connection metadata
  - latest successful repository snapshot
  - limited repo metadata
- Expose guarded PydanticAI tools for repository inspection:
  - list repository files
  - read repository file
  - search repository text
  - inspect package/config metadata
- Require PydanticAI structured output that matches the analysis contract.
- Require evidence references to specific log records and code paths.
- Store analysis output in SQLite and in `runtime/incidents/{incident_id}/analysis.json`.
- Update job, incident, and agent-run status transitions.
- Add confidence and severity fields to the analysis output.
- Add failure handling for missing evidence, missing snapshots, incomplete output, tool-limit exhaustion, and low-confidence analysis.

### Phase 5 Inputs

Phase 5 uses these Phase 4 artifacts:

- Incidents are created from real Grafana Cloud Loki logs.
- Each detected incident has `runtime/incidents/{incident_id}/logs.json`.
- Incidents can reference a repository connection.
- Repository snapshots can be synced under `runtime/repos/{repo_id}/snapshots/{commit_sha}`.
- New incidents queue an `incident_analysis` job.
- Local queue mode stores jobs in SQLite without requiring AWS SQS.
- The `agent_runs` table already exists but is not yet populated.
- The current local runtime may already contain queued incident-analysis jobs from Phase 4 testing.

The implemented Phase 5 path processes queued `incident_analysis` jobs locally, loads the incident evidence and repository snapshot, runs a guarded PydanticAI analysis loop, and persists structured output.

### Local Agent Runtime Shape

```text
queued incident_analysis job
  -> local incident analysis worker
      -> LocalAgentRuntime
          -> PydanticAI agent
              -> incident logs from runtime/incidents/{incident_id}/logs.json
              -> guarded repository tools
              -> latest successful repository snapshot
          -> structured analysis model
      -> agent_runs row
      -> runtime/incidents/{incident_id}/analysis.json
      -> incident/job status update
```

### Required Analysis Output

```json
{
  "incident_id": "string",
  "summary": "string",
  "severity": "low|medium|high|critical",
  "confidence": 0.0,
  "suspected_root_cause": "string",
  "evidence": [
    {
      "type": "log|code|config",
      "source": "string",
      "detail": "string"
    }
  ],
  "recommended_actions": ["string"],
  "slack_message": "string",
  "ticket_title": "string",
  "ticket_body": "string"
}
```

### Guardrails

- Use PydanticAI result validation for the final structured output.
- Read-only access to repository snapshots.
- No production secrets in agent context.
- Redact sensitive log fields.
- Limit file reads and search calls per incident.
- Limit total prompt/log context per incident.
- Reject direct filesystem access outside the existing repository inspection tools.
- Require final answers to cite evidence.
- Mark analysis as low confidence when evidence is insufficient.
- Mark the job failed only for runtime or persistence failures; low-confidence analysis should still be persisted as a completed analysis with low confidence and clear caveats.

### Expected Outcome

The local backend can process queued Phase 4 incidents and analyze known demo app failures by combining Loki logs with repository context through a guarded PydanticAI agent. Each successful run produces a validated structured analysis, persists it to SQLite and `analysis.json`, records an `agent_runs` entry, and updates the incident/job state for Phase 6 notification and ticket workflows.

### Completed Outcome

Phase 5 produced the local structured incident analysis loop:

- Pydantic models for bounded agent input, sanitized log evidence, repository context, evidence items, runtime limits, and structured analysis output.
- Runtime artifact helpers for loading `logs.json`, redacting/truncating log evidence, and writing `analysis.json`.
- `AgentRuntime` protocol and `LocalAgentRuntime` backed by PydanticAI.
- Guarded PydanticAI tools for repository file listing, file reading, text search, and metadata inspection.
- Tool-call, search-result, and file-read limits enforced per incident.
- Tenacity retry with exponential backoff for transient LLM provider failures such as timeouts, rate limits, and temporary server errors.
- Incident analysis service that creates and updates `agent_runs`, loads incident evidence, resolves the latest successful repository snapshot, invokes the runtime, persists structured output, and updates job/incident statuses.
- Local incident analysis worker with one-shot, loop, and job-specific modes.
- API support for `POST /api/v1/incidents/{incident_id}/analyze` and `GET /api/v1/incidents/{incident_id}/analysis`.
- `backend/local_testing.ipynb` workflow extended so local testing can run repo sync, Loki detection, incident analysis, table inspection, and analysis output inspection.
- Focused backend tests covering models, artifacts, runtime boundary, local runtime behavior, guarded tools, service behavior, worker behavior, API behavior, and retry/backoff.

Verification:

```text
259 passed
```

## Phase 6: Local End-To-End Workflow With Delivery Abstractions

**Status: Complete**

Connect the local analysis result to notification and ticket creation flows through a retry-safe delivery layer. This phase proves the backend behavior with fake/test adapters so automated tests and local smoke tests do not depend on external systems.

### Goals

- Add fake/test Slack delivery for local and automated testing.
- Add fake/test ticket delivery for local and automated testing.
- Generate Slack-ready short messages.
- Generate ticket-ready detailed incident records.
- Persist outbound delivery attempts and links.
- Add retry-safe delivery logic.
- Expose dashboard-ready incident status fields.

### Local End-To-End Path

```text
demo_order_service error injection
  -> Grafana Cloud Loki
  -> backend detection
  -> SQS analysis job
  -> LocalAgentRuntime
  -> structured analysis
  -> delivery service
  -> fake/test Slack notification
  -> fake/test ticket creation
  -> incident visible through backend dashboard API
```

### Expected Outcome

A complete local backend-only incident workflow works from injected demo error to generated analysis, notification payload, ticket payload, and dashboard API state.

### Completed Outcome

Phase 6 produced the backend delivery foundation:

- Delivery configuration for fake/real global mode plus per-channel Slack and ticket modes.
- Typed delivery schemas for Slack payloads, ticket payloads, delivery records, delivery requests, and delivery responses.
- Extended `delivery_records` persistence for provider metadata, idempotency keys, analysis output hashes, attempt counts, last-attempt timestamps, external IDs, external URLs, payload JSON, and errors.
- Delivery service contracts and result models.
- Fake Slack and fake ticket adapters for automated tests and local dry runs.
- Payload builders that map `IncidentAnalysisOutput` plus incident metadata into Slack and ticket payloads.
- Idempotency logic using `incident_id + delivery_type + analysis_output_hash`.
- Retry-safe orchestration that records queued, running, sent, failed, and skipped delivery states.
- `incident_delivery` queue message type and job type.
- Local incident delivery worker with one-shot, loop, and job-specific modes.
- Automatic delivery job creation after successful analysis while preserving manual API delivery.
- Delivery API support for triggering delivery and reading delivery records.
- Incident list/detail responses enriched with dashboard-ready delivery state.
- Local documentation and notebook smoke-test coverage for delivery.
- Focused tests for payload builders, adapters, idempotency, delivery records, service behavior, worker behavior, and API response shaping.

## Phase 7: Development Real Slack And Ticket Integrations

**Status: Complete**

Move from fake/test adapters to real Slack and one real ticketing platform while still running the backend locally. The real integrations should use the same delivery contracts, delivery records, idempotency, and retry behavior proven in Phase 6.

### Goals

- Add Slack integration using a development workspace/app.
- Add one ticketing integration, such as Jira, Linear, GitHub Issues, or another selected platform.
- Store credentials in `.env` locally.
- Persist external IDs and links.
- Add idempotency to avoid duplicate Slack messages or tickets.
- Add integration error handling and retries.
- Keep fake/test adapters available for automated tests and local dry runs.

### Expected Outcome

The local system can create real Slack messages and real tickets from demo incidents, while tests can still validate the delivery workflow without sending external messages.

### Completed Outcome

Phase 7 connected the Phase 6 delivery foundation to real development integrations:

- Real Slack adapter using a bot token and `chat.postMessage`.
- Slack external ID persistence using channel and timestamp.
- Slack permalink lookup for storing message links when Slack returns a permalink.
- Diagnostic warning logs for Slack permalink lookup failures without failing successful message delivery.
- Real GitHub Issues ticket adapter as the selected ticketing integration.
- GitHub issue external ID and `html_url` persistence.
- `.env`-based setup for Slack and GitHub credentials.
- Real-mode delivery remained opt-in while fake adapters stayed as the automated-test default.
- Local notebook flow extended to manually deliver a completed analysis to Slack and GitHub through backend APIs, then inspect incident state, jobs, and delivery records.
- Manual validation confirmed real Slack delivery and real GitHub issue creation from a completed incident analysis.

## Phase 8: Nuxt Desktop Dashboard And Local UI-Driven Testing

**Status: Complete**

Build the Vue TypeScript + Nuxt desktop web dashboard after the backend workflow works through direct API calls and real development integrations. The Nuxt app should run locally during development and call the local FastAPI backend API.

The frontend should be a client-side/static dashboard, not an SSR product site. The production target is a Nuxt static build hosted on Cloudflare Pages, with the backend base URL configured through environment/runtime configuration.

Phase 8 should make the UI look and behave like the final operational dashboard even though the runtime remains local. Local workers are started from terminals during this phase, but the UI should represent them as background automation so the same dashboard mental model works later when workers are cloud-managed.

### Goals

- Create a dedicated Nuxt 3 frontend application using Vue and TypeScript.
- Configure the app for desktop-first browser usage.
- Use client-side rendering/static output; do not require a Nuxt server for dashboard pages.
- Configure backend API base URL by environment, for example:
  - local: `http://127.0.0.1:{backend_port}`
  - production: API Gateway URL or custom API domain
- Add backend CORS support for local Nuxt development origins.
- Add a clean runtime status configuration so the dashboard can show:
  - queue mode, such as local queue simulation now and SQS later
  - agent runtime, such as local runtime now and AgentCore later
  - storage mode, such as local filesystem now and cloud storage later
  - Slack and ticket delivery modes, such as fake or real
- Build setup/readiness screens for:
  - GitHub repository connection
  - Loki/log source connection
  - Slack delivery configuration status
  - ticketing platform delivery configuration status
- Treat repository and Loki setup as required for detection and analysis.
- Treat Slack and ticket setup as required only for external delivery.
- Keep local secrets in backend `.env` for this phase; full UI-driven OAuth and secret lifecycle management moves to Phase 9.
- Build repository sync status views and allow user-triggered repo re-sync on demand.
- Build manual Loki detection controls for bounded local testing.
- Ensure manual Loki detection can drive the normal asynchronous workflow when workers are running:
  - detect logs
  - create or update incidents
  - enqueue analysis
  - analysis worker processes analysis
  - delivery worker sends Slack/ticket output
  - dashboard reflects each state transition
- Keep manual analyze and manual deliver controls as retry/debug actions.
- Build incident list and incident detail views.
- Show:
  - incident status
  - severity
  - summary
  - suspected root cause
  - evidence
  - recommended actions
  - Slack delivery status/link
  - ticket delivery status/link
- Add dashboard metrics:
  - detected incidents
  - incidents by severity
  - analysis success/failure count
  - notifications sent
  - tickets created
- Add desktop-oriented navigation, tables, filters, detail panels, and status views.
- Add API client utilities with typed request/response models.
- Add local error/loading/empty states for all dashboard workflows.
- Test in desktop browsers against the local FastAPI backend and terminal-driven local workers.

### Local Worker Model

Phase 8 uses worker-based terminal-driven local mode:

```text
Nuxt dashboard
  -> local FastAPI backend
      -> local queue mode records jobs
      -> terminal-run repo sync worker
      -> terminal-run Loki poll worker, when automated polling is desired locally
      -> terminal-run incident analysis worker
      -> terminal-run incident delivery worker
```

Manual buttons remain available, but the intended product behavior is automatic after setup. Once workers are configured and running, new Loki detections should progress through analysis and delivery without extra user action.

Automatic repository sync on new commits is intentionally deferred to Phase 8.1. Phase 8 only needs a clear user-triggered re-sync action.

### Expected Outcome

The full local workflow can be configured, triggered, monitored, and reviewed from a desktop Nuxt dashboard running in a browser. The UI should be production-shaped, while the runtime remains local and worker-driven.

### Completed Outcome

Phase 8 produced a Nuxt 3 + Vue + TypeScript desktop dashboard under `ai-ops-incident-automation-app/frontend/` that can drive and observe the local incident automation workflow through the FastAPI backend.

The completed dashboard includes:

- A production-oriented app shell with simplified navigation, page headers, global `System live` and `Workflow ready` status, refresh controls, and isolated Runtime Diagnostics access through Development Mode.
- Overview screen with readiness, incident health, delivery health, recent open incidents, and a recommended next action.
- Setup & Readiness screen with staged readiness cards, setup progress, GitHub repository connection creation, Loki-compatible log connection creation, frontend validation, and backend-owned live validation for GitHub and Loki inputs.
- Code Repository screen with repository/snapshot status, GitHub repository and commit links, user-triggered re-sync, and a simplified sync progress timeline.
- Log Incident Detection screen with bounded Loki detection controls, simplified scan types, current log query display, advanced query editing, and clear detection results.
- Incident Queue screen with open/resolved state filtering, resolution action, simplified incident table, delivery links, analysis status, and production-oriented summary cards.
- Incident Detail screen with normalized severity/status labels, analysis summary/root cause/evidence/actions, formatted Slack and ticket previews, compact delivery state, external delivery links, and aligned manual retry/delivery controls.
- Metrics Dashboard with state-aware metric filtering, normalized severity/status values, severity and status charts, delivery performance summary, and removal of inconsistent environment filtering.
- Runtime Diagnostics screen for development-only backend health, readiness, runtime modes, connection records, latest job metadata, worker roles, and worker mode.
- Shared frontend API client/types, loading/error/empty states, typed request/response handling, and responsive desktop-first styling.

Phase 8 also added support for resolving incidents, normalizing severity/status display values, removing the unused runtime label, and exposing worker mode through backend configuration.

## Phase 8.1: Automatic Repository Sync Trigger

**Status: Complete**

Add a focused worker capability that keeps the configured repository snapshot current when new Git commits are detected. This phase bridges the completed local dashboard workflow and the later production authorization/deployment phases by removing the need for users to manually re-sync after every repository change.

For now, the application supports one active repository connection. Multi-repository watching is intentionally deferred until project/tenant scoping is introduced later.

### Goals

- Create a new worker that checks the configured GitHub repository connection for new commits.
- Compare the latest remote commit on the configured branch with the latest stored repository snapshot.
- Trigger the existing repository sync flow automatically when a newer commit is detected.
- Reuse the existing repository sync endpoint/service and queued job model instead of creating a parallel sync path.
- Avoid duplicate sync jobs for the configured repository while a sync is already queued or running.
- Record enough job/status information for the Code Repository screen and Runtime Diagnostics screen to show automatic sync activity clearly.
- Add safe polling controls for local development, such as interval, one-shot mode, and graceful shutdown behavior.
- Keep the design compatible with a later production implementation that may use GitHub webhooks, EventBridge, scheduled Lambda, or another cloud trigger source.
- Add tests for commit detection, no-op behavior when the repository is already current, automatic sync job creation, duplicate-job prevention, and worker error handling.

### Local Worker Model

Phase 8.1 adds one more background worker to the local model:

```text
Nuxt dashboard
  -> local FastAPI backend
      -> local queue mode records jobs
      -> terminal-run repository commit watcher
          -> detects newer GitHub branch head
          -> triggers repository sync job
      -> terminal-run repo sync worker
      -> terminal-run Loki poll worker, when automated detection is desired locally
      -> terminal-run incident analysis worker
      -> terminal-run incident delivery worker
```

The dashboard should continue to treat repository sync as background automation. Manual re-sync remains available as an explicit fallback/debug action.

### Expected Outcome

When a configured repository receives a new commit on its tracked branch, the application detects the change and queues a repository sync automatically. The latest repository snapshot is updated without requiring the user to press the manual sync button, and the existing Repository screen reflects the resulting sync state.

### Completed Outcome

Phase 8.1 completed the local automatic repository freshness loop:

- Added safe Git branch validation and remote branch head lookup for detecting the latest configured branch commit.
- Added a repository commit watcher service that resolves the single active repository, compares the latest remote head with the latest completed snapshot, treats missing snapshots as requiring sync, no-ops when already current, and prevents duplicate queued/running sync jobs.
- Added watcher metadata to auto-created repository sync job payloads while preserving the existing `repo_sync` job type and `repo.sync.requested` queue message contract.
- Added a terminal-driven `app.workers.repository_commit_watcher` worker with one-shot mode, polling interval controls, optional repository ID override for testing, graceful shutdown, and structured local output.
- Extended the existing repository sync worker with continuous polling mode so queued repository sync jobs can be processed without manually passing each job ID.
- Updated local documentation and UI testing notes with repository commit watcher and continuous sync worker commands.
- Improved the Code Repository screen with a more prominent state-based sync button label instead of `Re-sync`.
- Improved Incident Queue resolved-state visibility with a green resolved action treatment.
- Improved Log Setup defaults by storing default scan mode, showing/editing default query and scan mode on the setup record, and using the saved defaults in Manual Log Detection.

Verification covered focused backend tests for Git client behavior, commit watcher service behavior, commit watcher worker behavior, and repo sync worker continuous mode, plus frontend typechecking for the related dashboard updates.

## Phase 9: Authentication, Tenancy, And UI-Driven Authorization

Add the security, tenancy, and connection lifecycle layer required before the backend is deployed as a remotely reachable production service. This phase follows the automatic repository sync trigger work and turns local `.env`-driven setup into backend-owned UI-driven authorization flows wherever possible.

Phase 9 should define application ownership boundaries before production infrastructure is introduced. The goal is to make every important resource belong to an authenticated user, workspace, or project, and to prepare the data model for migration from local SQLite to AWS Aurora in Phase 10.

### Goals

- Add user authentication with Clerk or another browser-friendly provider.
- Validate authenticated user identity in the FastAPI backend.
- Add tenant/project scoping for:
  - repository connections
  - Loki connections
  - incidents
  - jobs
  - agent runs
  - delivery records
  - repository snapshots and incident artifacts
- Add authorization checks to every project-scoped backend API.
- Add user, workspace/project, membership, and audit-log persistence.
- Add UI-driven connection lifecycle APIs:
  - start authorization
  - handle OAuth callback or credential submission
  - validate connection
  - list masked connection status
  - disconnect/revoke
  - reconnect/refresh
- Use clean OAuth or app-install flows wherever available:
  - GitHub App or GitHub OAuth for repository access and GitHub Issues
  - Slack OAuth for workspace/app installation
  - provider-native OAuth for Jira or Linear when added
- Support Loki/Grafana setup through the safest available provider flow. If API tokens are required, submit them through backend APIs, store them securely, and return only masked status to the UI.
- Define the production secret reference model for GitHub, Loki/Grafana, Slack, and ticketing credentials.
- Prepare the persistence model for AWS Aurora by replacing local-only assumptions with migration-ready project-scoped tables.
- Keep local development support for `.env`-based credentials and fake delivery modes.
- Add connection reset behavior for local/project cleanup when replacing foundational repo or Loki configuration.

### Expected Outcome

Users can sign in, manage project-scoped connections from the UI, and safely authorize GitHub, Loki/Grafana, Slack, and ticketing integrations without exposing raw credentials to the frontend. The backend enforces tenant/project boundaries and the data model is ready to move to AWS Aurora during deployment.

## Phase 10: AWS Foundation And Backend Deployment

Deploy the authenticated backend control plane and the shared AWS foundation that all later production workers depend on.

This phase provisions the durable production runtime: API Gateway, Lambda, SQS, Secrets Manager, AWS Aurora, IAM, networking, and environment configuration. It should deploy enough infrastructure for the backend to create jobs and persist project-scoped state, but the full production automation loop across all workers is completed in Phase 12.

### Goals

- Add Mangum wrapper around the FastAPI app.
- Deploy FastAPI to AWS Lambda behind API Gateway.
- Configure SQS in AWS.
- Move production secrets to AWS Secrets Manager.
- Use AWS Aurora as the production database.
- Add production database connection management suitable for Lambda and Aurora.
- Deploy schema migrations from the project-scoped Phase 9 model into Aurora.
- Configure networking required for Lambda-to-Aurora access.
- Configure IAM least-privilege access.
- Configure backend authentication middleware and CORS for deployed dashboard origins.
- Add deployment configuration and environment separation.
- Add deployment outputs needed by the frontend and worker phases.
- Verify deployed health, auth, database, secrets, and queue smoke tests.

### Production Control Plane Shape

```text
Nuxt static dashboard or API client
  -> API Gateway
      -> FastAPI Lambda with Mangum
          -> Clerk token validation and project authorization
          -> AWS Aurora
          -> SQS
          -> Secrets Manager
```

### Expected Outcome

The deployed backend can authenticate users, enforce project-scoped authorization, accept configuration, read/write persistent state in AWS Aurora, resolve secrets through AWS Secrets Manager, and enqueue work through AWS SQS. Production workers are not yet fully automated, but the infrastructure they need exists.

## Phase 11: Cloud Repository Storage And AWS AgentCore Runtime

Move repository snapshot storage and agent execution from local filesystem/runtime to AWS-managed infrastructure.

This phase focuses on the analysis execution environment, not the complete production event automation loop. Repository snapshots must become accessible to the deployed analysis runtime, and the local agent runtime contract must be preserved while adding AWS AgentCore support.

### Goals

- Create cloud repository storage using Amazon EFS or S3 Files.
- Define mount paths and workspace conventions for AgentCore.
- Adapt repository sync output so snapshots can be written to and resolved from the selected cloud workspace.
- Implement `AWSAgentCoreRuntime`.
- Pass incident payloads, repo snapshot references, and log evidence to AgentCore.
- Ensure AgentCore has only the tools and filesystem access it needs.
- Preserve guarded repository tools for list/read/search/inspect behavior against cloud-backed snapshots.
- Store agent run traces, outputs, and errors.
- Compare AWS AgentCore output with local agent output on the same test incidents.
- Keep local runtime support available for development and regression testing.

### Cloud Workspace Shape

```text
/mnt/repos/{project_id}/{repo_id}/snapshots/{commit_sha}
/mnt/incidents/{project_id}/{incident_id}/logs.json
/mnt/incidents/{project_id}/{incident_id}/analysis.json
```

### Expected Outcome

The same analysis contract that worked locally now runs through AWS AgentCore against cloud-backed repository context, with project-scoped incident evidence and repository snapshots available to the agent runtime.

## Phase 12: Production Workers, Triggers, And Incident Automation

Move the local terminal-driven workers and manual trigger workflow into production-grade automation.

Phase 10 provides the AWS foundation. Phase 11 provides cloud repository storage and AgentCore execution. Phase 12 wires the full asynchronous workflow together with production triggers, deployed worker configuration, retries, dead-letter handling, and observability.

### Goals

- Keep manual trigger and manual detection endpoints for debugging and support use.
- Add Grafana/Loki alert webhook ingestion, scheduled Loki polling, or another production log trigger path.
- Support Loki query lookup around alert timestamps and bounded windows.
- Bound the log time window to avoid excessive queries.
- Add incident deduplication and suppression windows.
- Add severity mapping rules.
- Deploy and configure the production repository commit watcher trigger or schedule.
- Deploy and configure the production repository sync worker.
- Deploy and configure the production incident analysis worker using AWS AgentCore.
- Deploy and configure the production incident delivery worker for Slack and ticketing.
- Define worker concurrency, timeout, retry, and idempotency behavior for each job type.
- Add dead-letter queues or equivalent failure capture for failed worker jobs.
- Add worker observability for queue depth, job age, failures, retry counts, and delivery outcomes.
- Ensure all trigger and worker paths preserve project scoping and authorization boundaries.

### Preferred Production Automation Shape

```text
Grafana/Loki alert
  -> authenticated or signed backend webhook
  -> create or update project-scoped incident
  -> enqueue SQS analysis job
  -> AgentCore analysis
  -> Slack and ticket delivery
  -> dashboard update

GitHub commit event or scheduled repository watcher
  -> detect newer configured branch head
  -> enqueue SQS repository sync job
  -> update cloud repository snapshot
  -> analysis jobs use the latest available snapshot
```

### Expected Outcome

Production triggers and deployed workers can run the same end-to-end automation proven locally: repository freshness, Loki incident detection, AgentCore analysis, Slack/ticket delivery, retries, and dashboard state updates.

## Phase 13: Nuxt Static Dashboard Against Deployed Backend

Deploy the existing Nuxt dashboard as a static site on Cloudflare Pages and validate it against the deployed authenticated AWS backend through API Gateway.

This phase should stay focused on frontend hosting, environment wiring, authentication flow behavior, CORS, and deployed smoke testing. New backend capabilities and new workflow automation belong in earlier backend/worker phases or later hardening phases.

### Goals

- Configure Nuxt production API base URL to the deployed API Gateway URL or custom backend API domain.
- Build the Nuxt app as static frontend assets.
- Deploy the static frontend to Cloudflare Pages.
- Configure Cloudflare Pages environment variables for development, staging, preview, and production deployments.
- Configure custom domain and HTTPS for the dashboard if needed.
- Configure FastAPI CORS to allow the Cloudflare Pages domain and local development origins.
- Confirm Clerk authentication and route/session behavior works from the Cloudflare-hosted dashboard.
- Confirm API Gateway routes are reachable from the Cloudflare-hosted dashboard with authenticated requests.
- Test setup and authorization flows against the deployed backend.
- Test repository connection and sync status.
- Test log source connection.
- Test incident dashboard loading.
- Verify Slack and ticket links open correctly.
- Confirm incident state transitions are visible from the desktop browser.
- Confirm direct browser refresh works for dashboard routes.
- Confirm preview deployments can point at development/staging API URLs.
- Add deployed frontend smoke checks for login, setup status, repository status, incident list, incident detail, and metrics pages.

### Expected Outcome

The Cloudflare Pages-hosted Nuxt dashboard can operate against the deployed AWS backend through API Gateway with authentication, project-scoped authorization, correct environment configuration, and reliable browser routing.

## Phase 14: Production Hardening

Prepare the deployed system for safer real-world use beyond the controlled demo.

This phase hardens already implemented capabilities for production scale and operational reliability. It should not reintroduce features already completed locally, such as basic incident resolution or local delivery idempotency, except where they need stronger production controls.

### Goals

- Add or strengthen audit logs for connection changes and incident actions.
- Add rate limits and payload limits.
- Add data retention policies for logs, repo snapshots, and agent outputs.
- Add PII/secrets redaction for logs and repository context.
- Add Aurora backup, restore, migration rollback, and connection-pool validation.
- Add monitoring, alerts, and dashboards for the incident automation system itself.
- Add production worker SLOs for queue latency, processing latency, failure rate, and delivery success.
- Add cost controls for model and AgentCore usage.
- Add security review coverage for auth, tenant isolation, webhook validation, secrets, and repository access.
- Add stronger RAG/agent evaluation gates before enabling high-impact automation.
- Add operational runbooks for failed workers, stuck jobs, failed deliveries, invalid credentials, and Aurora connectivity failures.
- Add broader incident lifecycle controls such as acknowledge, assign, suppress, and reopen if needed.

### Expected Outcome

The system becomes safer and more observable to run against non-demo repositories and production log sources, with clearer operational controls, rollback paths, retention policies, and cost/security guardrails.

## Phase 15: Optional Advanced Capabilities

These are intentionally deferred until the deployed incident-analysis loop is reliable.

Phase 15 should contain optional product and intelligence upgrades, not baseline production readiness. Items that are already implemented locally, such as GitHub issue creation or simple commit freshness, should only appear here when the scope is meaningfully broader.

### Candidate Enhancements

- Repository indexing and retrieval using vector search.
- Hybrid code search combining lexical and semantic retrieval.
- Commit-aware semantic index updates that refresh embeddings or retrieval metadata when repository snapshots change.
- Automatic runbook suggestion.
- Automatic PR or patch generation behind human approval.
- Additional ticketing and incident-management integrations such as Jira, Linear, PagerDuty, ServiceNow, or bidirectional ticket sync.
- Multi-service incident correlation.
- LangFuse or equivalent advanced LLM/agent observability beyond baseline production monitoring.
- Self-hosted model serving with vLLM if cost, privacy, or control requires it.

## Local Development Validation Checklist

The local system is considered ready for AWS deployment only when these pass:

- Demo order service runs locally.
- Intentional errors can be injected.
- Logs are visible in Grafana Cloud Loki through the existing Alloy setup.
- Backend runs locally with SQLite.
- Backend can create GitHub and Loki connection records.
- Backend can sync the demo repo into `runtime/repos`.
- Repository commit watcher can detect a newer configured branch head and queue repository sync automatically.
- Local queue mode records repository sync and incident jobs, with the same message contracts used for SQS later.
- Backend can trigger incident detection from Loki logs.
- Backend can detect incidents from Grafana Cloud Loki through `/api/v1/incidents/detect/loki`.
- Incident deduplication works for repeated identical errors.
- Local agent produces structured JSON analysis.
- Analysis includes log and code evidence.
- Fake/test Slack and ticket adapters receive correct payloads.
- Real development Slack and ticket integrations can be exercised locally without duplicate deliveries.
- Dashboard APIs show complete incident state.
- Backend exposes the active runtime modes clearly enough for the dashboard.
- FastAPI CORS allows the local Nuxt development origin.
- Nuxt desktop dashboard can drive the local workflow from a browser.
- Terminal-driven local workers can process the queued sync, analysis, and delivery work while the dashboard shows state transitions.

## Production Deployment Validation Checklist

The production system is considered usable only when these pass:

- Users can sign in through Clerk or the selected authentication provider.
- Backend APIs validate authenticated requests and enforce project-scoped authorization.
- UI-driven integration setup works for GitHub, Slack, and ticketing through OAuth or app-install flows where available.
- Loki/Grafana credentials are submitted and stored through backend-owned secure credential handling.
- FastAPI runs behind API Gateway and Lambda through Mangum.
- AWS SQS is used for asynchronous jobs.
- Secrets are stored in AWS Secrets Manager.
- Database persistence survives Lambda restarts.
- Repository sync writes to cloud workspace storage.
- AWS AgentCore can access the expected repo snapshot and incident files.
- AgentCore returns the same structured contract as the local agent.
- Grafana/Loki alert or webhook trigger creates incidents.
- Slack messages are delivered once per incident update.
- Tickets are created once and updated when repeated incidents occur.
- Cloudflare Pages-hosted Nuxt dashboard works against the deployed backend through API Gateway.
- Logs, metrics, and failure states are observable.

## Current Definition Of Success

The first complete milestone is reached when:

- `demo_order_service/` emits a known intentional error.
- The error appears in Grafana Cloud Loki.
- The backend creates an incident.
- The incident is processed through SQS.
- The agent inspects the related repository snapshot.
- The agent returns structured, evidence-backed root-cause analysis.
- Slack receives a short summary.
- A ticket is created with detailed analysis.
- The Nuxt desktop dashboard shows the incident, severity, analysis, evidence, Slack link, and ticket link.
- The same behavior works first locally and then through the deployed authenticated AWS backend.
