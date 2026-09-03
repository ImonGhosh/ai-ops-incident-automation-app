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
- Background workers are run outside the UI. In local Phase 8 testing they are terminal processes, while later phases may run them as cloud services.

The main UI should present the workflow as background automation without exposing the execution model. In local development, that automation is powered by terminal-driven workers. In production, the same UI model should work when those workers become SQS, Lambda, AgentCore, and cloud-triggered processes.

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

When background workers are running, manual Loki detection should be able to start the full asynchronous cycle:

```text
manual Loki detection
  -> create or update incidents
  -> enqueue incident analysis jobs
  -> background analysis worker processes jobs
  -> successful analysis queues delivery jobs
  -> background delivery worker processes jobs
  -> dashboard shows incident, analysis, and delivery links
```

If workers are not running, the main UI should still show queued and pending states clearly without assuming whether the worker runtime is local or cloud-hosted.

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

The UI should not start or stop OS processes in Phase 8. The main product UI should show user-relevant background processing states and job progress from backend APIs, while local runtime details should be reserved for Development Mode.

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
- Repository connection configured.
- Loki connection configured.
- Repository snapshot available.
- Delivery configured.
- Full local workflow ready.

For Phase 8, local secrets remain backend-owned through `.env`. The dashboard can create/list GitHub and Loki connection records through the existing APIs, but production-grade OAuth and secret lifecycle management are deferred to Phase 9.

Slack and ticket setup in Phase 8 should show configured/not configured status and the active delivery mode. If additional backend support is needed, add safe status endpoints that never return raw secrets.

## Development Mode

Phase 8 should keep the primary dashboard polished and production-like. Backend/runtime details that are useful for local testing should move into a dedicated Development Mode area instead of appearing throughout the main workflow screens.

The main UI must remain fully useful when Development Mode is disabled. It should show readiness, required user actions, queued/processing/completed/failed states, incident details, analysis results, delivery links, and metrics using product-oriented language.

Development Mode should be an explicit diagnostic workspace for testers and developers. When enabled, expose a separate navigation tab called `Development Mode` that can show:

- backend health, readiness, and version
- runtime environment
- queue mode
- agent runtime
- storage mode
- Slack and ticket delivery modes
- GitHub and Loki connection IDs
- repository snapshot IDs, commit metadata, and internal sync state
- job IDs, job payloads, resource IDs, queue message IDs, and raw errors
- worker model and required local workers
- local Phase 8 notes such as workers being run from terminals

Do not let Development Mode become required for normal operation. A user should be able to complete setup, sync repositories, run detection, inspect incidents, retry analysis/delivery, and review metrics from the main UI without enabling it.

Low-level runtime configuration should still be exposed safely by the backend for Development Mode.

Add an explicit backend runtime status concept, exposed to the frontend through a read-only endpoint such as:

```text
GET /api/v1/runtime/status
```

The response should let the dashboard show:

- queue mode, for example `local`
- agent runtime, for example `local`
- storage mode, for example `local`
- Slack delivery mode, for example `fake` or `real`
- ticket delivery mode, for example `fake` or `real`
- relevant backend version/environment fields

Suggested environment shape:

```text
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
- product readiness
- GitHub repository connection status
- Loki connection status
- latest repository sync status
- Slack delivery readiness/status
- ticket delivery readiness/status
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

The UI should communicate that detection flows into analysis and delivery through background processing.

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
26. Keep the main UI runtime-agnostic and production-clean, move backend/runtime/worker diagnostics into an explicit Development Mode tab, and ensure queued/pending background-processing states remain clear without exposing local terminal-worker details in primary workflows.
27. Validate the local workflow in a desktop browser against FastAPI and terminal-driven workers.

## UI Optimization

After end to end, we will do an additional UI polish pass. The goal is to make the dashboard more intuitive, production-like, and easier to scan without changing the underlying backend workflow.

### UI Sections

- **Layout & Navigation:** 
- **Overview:** 
- **Setup & Readiness:**
- **Code Repository:**
- **Log Incident Detection:**
- **Incident Queue:**
- **Metrics Dashboard:**
- **Runtime Diagnostics:**

### Changes specific to "Setup & Readiness" Tab

1. Update the page header to match the Overview pattern:
   - `Readiness Control`
   - short muted description below it
   - remove redundant `Setup` eyebrow
2. Replace the current six readiness cards with clearer cards:
   - `System`
   - `Workflow`
   - `Code Repository`
   - `Log Source`
   - `Repository Snapshot`
   - `Delivery`
3. Add short state-specific descriptions to each readiness card.
4. Ensure the `Workflow` card uses the same `full_workflow_ready` logic as:
   - top bar `Workflow ready`
   - Overview `Workflow` card
5. Replace the confusing `Loading / Pending / Failed / Completed` row with a guided setup progress strip:
   - `System reachable`
   - `Repository connected`
   - `Snapshot synced`
   - `Log source connected`
   - `Delivery configured`
   - `Workflow ready`
6. Remove the four lower readiness panels:
   - `Workflow readiness`
   - `Automation readiness`
   - `Delivery readiness`
   - `Configuration summary`
7. Add one contextual `Readiness Details` panel tied to the selected top readiness card.
8. Make each readiness card selectable, with `Workflow` selected by default.
9. Emphasize the main editable setup cards:
   - rename `GitHub repository connections` to `Code Repository Connection`
   - rename `Loki log source connections` to `Log Connection`
   - use subtle accent styling to make them feel primary/actionable
10. Add log source helper copy:
    - `Only Loki-compatible log sources are supported currently.`
11. Add frontend form validation:
    - required fields
    - GitHub owner/repo/branch format checks
    - Loki URL format checks
    - non-empty LogQL query
    - clear inline validation messages
    - disable submit until basic validation passes
12. Add backend-owned live validation for create flows:
    - verify GitHub owner/repo exists and branch is accessible
    - verify Loki-compatible endpoint is reachable
    - verify Loki credentials are configured and accepted where practical
    - verify default LogQL query with a safe bounded check
13. Return stable validation errors from the backend.
14. Ensure `connection_status = configured` means the connection was validated enough to use, not merely saved.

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
