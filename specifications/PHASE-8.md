# Phase 8: Nuxt Desktop Dashboard And Local UI-Driven Testing

## Overview

Phase 8 builds the first product dashboard for the AI-Ops Incident Automation app.

The backend workflow from Phases 1-7 already works through direct API calls: repository connection and sync, Loki-backed incident detection, incident evidence storage, local agent analysis, Slack delivery, GitHub Issues ticket creation, delivery records, and dashboard-ready incident responses.

Phase 8 turns that backend into a desktop browser experience using Nuxt 3, Vue, and TypeScript. The dashboard should look and behave like the final operational UI, while the runtime remains local:

- FastAPI runs locally with `uvicorn`.
- SQLite remains the local database.
- Queueing runs in local mode.
- Repository and incident artifacts stay on the local filesystem.
- The agent runtime is `LocalAgentRuntime`.
- Slack and ticket delivery may be fake or real depending backend `.env`.
- Workers are run from terminals, not controlled by the UI.

The UI should present the workflow as background automation. In local development, that automation is powered by terminal-driven workers. In production, the same UI model should work when those workers become SQS, Lambda, AgentCore, and cloud-triggered processes.

## Product Behavior

The ideal product behavior is:

1. User completes required setup.
2. System keeps repository context available.
3. System detects incidents from Loki.
4. System analyzes incidents asynchronously.
5. System delivers Slack and ticket output.
6. Dashboard reflects every state transition.

Phase 8 should preserve manual controls for local testing and support/debug work, but manual controls are not the primary product model.

Manual controls in Phase 8:

- Trigger repository re-sync.
- Trigger bounded Loki incident detection.
- Trigger or retry incident analysis.
- Trigger or retry incident delivery.
- Refresh status views.

When the local workers are running, manual Loki detection should be able to start the full asynchronous cycle:

```text
manual Loki detection
  -> create or update incidents
  -> enqueue incident analysis jobs
  -> terminal-run analysis worker processes jobs
  -> successful analysis queues delivery jobs
  -> terminal-run delivery worker processes jobs
  -> dashboard shows incident, analysis, and delivery links
```

If workers are not running, the UI should still show queued jobs and pending states clearly.

## Local Runtime Model

Phase 8 uses worker-based terminal-driven local mode.

```text
Nuxt dashboard
  -> local FastAPI backend
      -> SQLite
      -> local queue mode job records
      -> local filesystem runtime storage
      -> terminal-run repo sync worker
      -> terminal-run Loki polling worker, when automated detection is desired
      -> terminal-run incident analysis worker
      -> terminal-run incident delivery worker
```

The UI should not start or stop OS processes in Phase 8. It should show runtime mode, worker-dependent queued states, and job progress from backend APIs.

## Setup Strategy

Phase 8 setup should be a readiness-oriented UI, not a production credential manager.

Required for detection and analysis:

- GitHub repository connection.
- Loki/log source connection.
- Successful repository sync.

Required for external delivery:

- Slack delivery configuration.
- Ticketing delivery configuration.

Setup completion should be staged, not a single all-or-nothing state:

- Backend reachable.
- Runtime profile loaded.
- Repository connection configured.
- Loki connection configured.
- Repository snapshot available.
- Delivery configured.
- Full local workflow ready.

For Phase 8, local secrets remain backend-owned through `.env`. The dashboard can create/list GitHub and Loki connection records through the existing APIs, but production-grade OAuth and secret lifecycle management are deferred to Phase 9.

Slack and ticket setup in Phase 8 should show configured/not configured status and the active delivery mode. If additional backend support is needed, add safe status endpoints that never return raw secrets.

## Dev Mode Switching

Phase 8 should clean up runtime mode visibility and configuration.

Add an explicit backend runtime profile/status concept, exposed to the frontend through a read-only endpoint such as:

```text
GET /api/v1/runtime/status
```

The response should let the dashboard show:

- runtime profile, for example `local-dev`
- queue mode, for example `local`
- agent runtime, for example `local`
- storage mode, for example `local`
- Slack delivery mode, for example `fake` or `real`
- ticket delivery mode, for example `fake` or `real`
- relevant backend version/environment fields

Suggested environment shape:

```text
RUNTIME_PROFILE=local-dev
QUEUE_MODE=local
AGENT_RUNTIME=local
STORAGE_MODE=local
DELIVERY_MODE=fake
SLACK_DELIVERY_MODE=fake
TICKET_DELIVERY_MODE=fake
```

`QUEUE_MODE` is the source of truth for queue behavior. The dashboard should not have to infer runtime behavior from scattered settings.

## Frontend Architecture

Create a dedicated frontend application under the app directory, for example:

```text
ai-ops-incident-automation-app/
  frontend/
    nuxt.config.ts
    package.json
    app.vue
    pages/
    components/
    composables/
    types/
```

Use:

- Nuxt 3.
- Vue.
- TypeScript.
- Client-side/static dashboard behavior.
- Runtime-configured public backend API base URL.
- Desktop-first layout.

The frontend should be designed as an operational dashboard, not a marketing site. Prioritize dense, scannable information, stable tables, filters, clear status labels, and direct drill-down paths.

## Core Screens

### Setup And Readiness

Show:

- backend reachability
- runtime profile and modes
- GitHub repository connection status
- Loki connection status
- latest repository sync status
- Slack delivery mode/status
- ticket delivery mode/status
- full workflow readiness

Actions:

- create GitHub connection
- create Loki connection
- trigger repository sync
- refresh status

### Repository

Show:

- configured repository
- default branch
- connection status
- last sync job ID/status
- latest snapshot metadata if available

Actions:

- re-sync repository on demand
- inspect current snapshot metadata if available

Automatic repo sync on new commits is out of scope for Phase 8.

### Incident Detection

Show:

- selected Loki connection
- default LogQL query
- bounded lookback controls
- detection mode
- detection result summary
- created/updated incident IDs
- queued analysis job IDs

Actions:

- run manual bounded Loki detection
- refresh incidents/jobs

The UI should communicate that once workers are running, detection flows into analysis and delivery automatically.

### Incidents

Show a desktop-oriented incident table:

- title
- service
- environment
- severity
- status
- occurrence count
- first seen
- last seen
- delivery status
- Slack link if available
- ticket link if available

Include filters for:

- status
- severity
- service
- environment
- delivery state

### Incident Detail

Show:

- incident metadata
- status timeline where possible
- severity
- summary
- occurrence count
- fingerprint
- source repository/log connection IDs
- delivery state

Analysis section:

- summary
- confidence
- suspected root cause
- evidence list
- recommended actions
- Slack message
- ticket title/body

Delivery section:

- Slack status and external link
- ticket status and external link
- errors if delivery failed

Actions:

- analyze or retry analysis
- deliver or retry delivery
- refresh

### Metrics

Show dashboard metrics derived from existing APIs:

- total detected incidents
- incidents by severity
- incidents by status
- analysis completed/failed counts
- Slack notifications sent
- tickets created
- delivery failures

If a dedicated metrics API does not exist yet, compute first-pass metrics client-side from incident and delivery state where practical. Add a backend metrics endpoint only if it meaningfully simplifies the UI or avoids excessive calls.

## Task List

1. Add backend CORS configuration for the local Nuxt dev origin.
2. Add explicit backend runtime profile/mode settings with `QUEUE_MODE` as the canonical queue selector.
3. Add a read-only runtime status endpoint for the dashboard.
4. Add safe integration status fields or endpoints if existing APIs do not expose enough setup readiness information.
5. Ensure dashboard-facing backend APIs return stable error shapes and never return raw secrets or tokens.
6. Scaffold the Nuxt 3 + Vue + TypeScript frontend application.
7. Configure static/client-side dashboard behavior.
8. Configure the public backend API base URL through Nuxt runtime config.
9. Define frontend TypeScript types matching current backend schemas.
10. Build typed API client utilities for health, runtime status, connections, repo sync, repo inspection, Loki detection, incidents, analysis, delivery, and jobs.
11. Build the desktop application shell with navigation, page layout, shared status components, and refresh behavior.
12. Build the setup/readiness screen using backend reachability, runtime status, GitHub/Loki connection state, repo sync state, and Slack/ticket delivery status.
13. Build GitHub repository connection creation/listing in the setup flow.
14. Build Loki connection creation/listing in the setup flow.
15. Build repository sync view and user-triggered re-sync action.
16. Build job status displays for queued, running, completed, and failed repo sync work.
17. Build manual bounded Loki detection controls.
18. Show Loki detection results, including created incidents, updated incidents, matched log count, fingerprint count, and queued analysis job IDs.
19. Build incident list view with desktop table layout and filters for status, severity, service, environment, and delivery state.
20. Build incident detail view with metadata, severity, status, occurrence count, fingerprint, source connection IDs, and delivery state.
21. Build analysis display for summary, confidence, suspected root cause, evidence, recommended actions, Slack message, ticket title, and ticket body.
22. Build delivery display for Slack status/link, ticket status/link, delivery errors, and retry/debug actions.
23. Add manual analyze and manual deliver actions as retry/debug controls.
24. Build metrics view for detected incidents, severity distribution, incident status distribution, analysis completed/failed counts, notifications sent, tickets created, and delivery failures.
25. Add loading, error, empty, queued, running, failed, and completed states across all workflows.
26. Keep worker execution terminal-driven and make pending queued states clear when workers are not running.
27. Validate the local workflow in a desktop browser against FastAPI and terminal-driven workers.

## Local Test Flow

Use the following flow to validate Phase 8:

1. Start `demo_order_service`.
2. Start Grafana Alloy for demo log shipping.
3. Start the AI-Ops FastAPI backend.
4. Start the Nuxt dev server.
5. Start terminal-driven workers as needed:
   - repo sync worker for queued repo sync jobs
   - incident analysis worker for queued analysis jobs
   - incident delivery worker for queued delivery jobs
   - Loki polling worker only when testing automated local detection
6. Use the dashboard setup screen to create or inspect repository and Loki connections.
7. Trigger repository sync from the dashboard.
8. Inject a demo error.
9. Trigger bounded Loki detection from the dashboard, or allow the Loki polling worker to detect it.
10. Watch the incident move through detected, analysis, and delivery states.
11. Open incident detail and verify analysis, evidence, Slack link, and ticket link.
12. Verify dashboard metrics update.

## Out Of Scope

These are intentionally deferred:

- Clerk authentication.
- Multi-tenant/project authorization.
- Production OAuth/app-install flows.
- Secure UI-driven secret storage.
- AWS deployment.
- Cloud worker orchestration.
- AgentCore runtime.
- Production Grafana alert webhook ingestion.
- Automatic repository sync on new commits.
- Starting or stopping local worker processes from the UI.

## Expected Outcome

At the end of Phase 8, the local backend workflow can be configured, triggered, monitored, and reviewed from a polished desktop Nuxt dashboard.

The dashboard should be ready to carry forward into deployment phases with minimal UI changes. Later phases should replace local terminal-driven workers and `.env`-based credentials with authenticated, project-scoped, cloud-managed equivalents.
