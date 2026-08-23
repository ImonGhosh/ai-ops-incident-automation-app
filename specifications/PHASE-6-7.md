# Phase 6-7: Local Delivery Workflow With Real Development Integrations

## Overview

This combined phase connects completed Phase 5 incident analysis to Slack notification and ticket creation flows.

Phase 6 establishes the delivery foundation: typed payload generation, delivery records, idempotency, retry-safe execution, fake/test adapters, worker/API entry points, and dashboard-ready incident fields.

Phase 7 uses that same foundation with real development integrations while the backend still runs locally. The goal is to make the later Nuxt dashboard testable against real Slack messages and real tickets, not only fake local payloads.

This phase remains backend-first. The Nuxt dashboard is now Phase 8 and should consume the APIs and status fields created here.

## Current Inputs

The implementation should consume artifacts already produced by Phase 5:

- `runtime/incidents/{incident_id}/analysis.json`
- `agent_runs.output_json`
- `IncidentAnalysisOutput.slack_message`
- `IncidentAnalysisOutput.ticket_title`
- `IncidentAnalysisOutput.ticket_body`
- incident metadata from SQLite
- existing `delivery_records` table model as the persistence starting point

The analysis output is already structured and validated. Phase 6-7 should not re-run root-cause analysis or ask the model to rewrite the incident unless a later enhancement explicitly adds that.

## Confirmed Phase 5 Delivery Source

Task 1 review confirmed the exact completed-analysis source that Phase 6-7 should consume.

The primary delivery source is:

```text
runtime/incidents/{incident_id}/analysis.json
```

Phase 5 writes this file from the validated `IncidentAnalysisOutput` by calling `write_incident_analysis_output(...)` inside `process_incident_analysis_job(...)`. The existing `GET /api/v1/incidents/{incident_id}/analysis` endpoint also reads this file, validates it as `IncidentAnalysisOutput`, and verifies that `analysis.incident_id` matches the requested incident.

The database mirror is:

```text
agent_runs.output_json
```

Phase 5 stores the same structured output in the completed `agent_runs` row through `mark_agent_run_completed(...)`. This should be treated as the audit/trace copy, not the first delivery source, because the existing public analysis API uses `analysis.json` as the readable artifact.

The incident row is not enough for delivery by itself. It only carries dashboard-level fields such as status, severity, and summary after analysis. It does not store `slack_message`, `ticket_title`, `ticket_body`, evidence, confidence, or recommended actions.

Delivery should therefore use this readiness contract:

- The incident exists.
- The incident has `status = analysis_completed`.
- `runtime/incidents/{incident_id}/analysis.json` exists.
- The file validates as `IncidentAnalysisOutput`.
- The validated output has the same `incident_id` as the incident being delivered.

If this contract is not met, delivery should fail clearly and should not create external Slack messages or tickets. The initial delivery implementation should not silently fall back to stale or mismatched analysis output.

## Target Local Flow

```text
demo_order_service error injection
  -> Grafana Cloud Loki
  -> backend Loki detection
  -> incident_analysis job
  -> LocalAgentRuntime
  -> analysis.json and agent_runs.output_json
  -> incident_delivery job or delivery API call
  -> delivery service
      -> Slack adapter
      -> ticket adapter
  -> delivery_records
  -> incident dashboard-ready status
```

## Integration Strategy

Use a small delivery adapter boundary so fake/test adapters and real adapters share the same service logic.

Required adapters:

- Fake/test Slack adapter for tests and dry runs.
- Fake/test ticket adapter for tests and dry runs.
- Real Slack adapter for a development Slack workspace.
- Real ticket adapter for one selected ticketing platform.

The preferred Slack implementation is a bot-token based development app because it can return message metadata that can be stored as an external ID/link. Incoming webhooks may be useful as a fallback, but they are less useful if they cannot provide stable message links.

The ticket provider must be selected before implementation. If no other platform is chosen, use GitHub Issues as the default development ticket target because it has a simple incident-to-ticket mapping and fits the repository-centered project.

## Configuration

Local credentials must live in `backend/.env` and must not be committed.

Expected configuration shape:

```text
DELIVERY_MODE=fake|real
SLACK_DELIVERY_MODE=fake|real
TICKET_DELIVERY_MODE=fake|real

SLACK_BOT_TOKEN=
SLACK_CHANNEL_ID=

TICKET_PROVIDER=github|jira|linear
TICKET_BASE_URL=
TICKET_PROJECT_KEY=
TICKET_REPOSITORY=
TICKET_API_TOKEN=
```

The exact ticket variables may vary by provider. Keep provider-specific settings isolated in the ticket adapter.

Automated tests must not require real Slack, real ticketing credentials, network access, or external API calls.

## Delivery Records

Use `delivery_records` as the durable source of truth for outbound delivery attempts.

Each delivery record should capture:

- incident ID
- delivery type: `slack` or `ticket`
- target: channel, project, repository, queue, or webhook identifier
- status: `queued`, `running`, `sent`, `failed`, or `skipped`
- provider/external ID where available
- provider/external URL where available
- serialized payload
- error message when failed
- timestamps

Add an idempotency strategy so repeated delivery attempts do not create duplicate Slack messages or duplicate tickets for the same completed analysis. A practical key is:

```text
incident_id + delivery_type + analysis_output_hash
```

If the same delivery was already sent successfully, later attempts should return the existing delivery record instead of sending again.

## Backend API Shape

Add backend endpoints suitable for direct API testing and later Phase 8 dashboard use:

- `POST /api/v1/incidents/{incident_id}/deliver`
- `GET /api/v1/incidents/{incident_id}/deliveries`
- `GET /api/v1/deliveries/{delivery_id}`

The deliver endpoint should require an existing completed analysis. It should fail clearly if `analysis.json` is missing or invalid.

Incident list/detail responses should expose dashboard-ready delivery state, including:

- analysis status
- Slack delivery status and link
- ticket delivery status and link
- overall delivery status

## Worker Shape

Add an `incident_delivery` job type and local worker:

```text
queued incident_delivery job
  -> local incident delivery worker
      -> load completed analysis
      -> create or reuse delivery records
      -> send Slack payload
      -> create ticket payload
      -> update delivery statuses
      -> update incident delivery status
```

Manual API-driven delivery is useful for development, but the normal workflow should support automatic delivery after successful analysis.

## Error Handling

Delivery should be resilient and independently tracked per target.

- Slack failure should not prevent ticket delivery from being attempted.
- Ticket failure should not erase or roll back successful Slack delivery.
- Partial success should be visible through incident status and delivery records.
- Provider errors should be persisted with enough context to debug without exposing secrets.
- Retry logic should be safe under repeated worker runs.
- Low-confidence analyses may still be delivered if Phase 5 completed successfully, but the payload should preserve the confidence value and caveats from the analysis.

## Security And Safety

- Never log or persist provider tokens.
- Redact secrets from errors before storing them.
- Keep fake/test adapters as the default in tests.
- Make real external delivery opt-in through `.env`.
- Avoid sending external messages from test suites.
- Do not expose credentials through API responses.

## Task List

1. Review current Phase 5 analysis persistence and confirm the exact source of completed analysis for delivery.
2. Extend configuration for delivery mode, Slack settings, and ticket provider settings.
3. Add delivery schemas for Slack payloads, ticket payloads, delivery records, and delivery responses.
4. Extend `delivery_records` persistence if needed for idempotency keys, attempt counts, or provider metadata.
5. Add delivery service interfaces and result models.
6. Implement fake/test Slack and ticket adapters.
7. Implement real Slack adapter for a development Slack workspace.
8. Select and implement one real ticket adapter, defaulting to GitHub Issues if no other provider is chosen.
9. Add payload builders that map `IncidentAnalysisOutput` plus incident metadata into Slack and ticket payloads.
10. Add idempotency logic to reuse already-sent delivery records for the same incident, target, and analysis output.
11. Add retry-safe delivery orchestration that records queued, running, sent, failed, and skipped states.
12. Add `incident_delivery` queue message type and job type.
13. Add local incident delivery worker with one-shot, loop, and job-specific modes.
14. Wire automatic delivery after successful analysis, while preserving manual delivery through API.
15. Add delivery API routes for triggering delivery and reading delivery state.
16. Extend incident list/detail responses with dashboard-ready delivery status and links.
17. Update `backend/README.md` with local fake-mode and real-mode delivery setup.
18. Extend `backend/local_testing.ipynb` with delivery smoke-test cells.
19. Add focused unit tests for payload builders, adapters, idempotency, service behavior, worker behavior, and API responses.
20. Add mocked integration tests proving real adapters do not send duplicate Slack messages or duplicate tickets.
21. Run the backend test suite and update expected verification counts in docs.

## Completion Criteria

This combined phase is complete when:

- A completed Phase 5 analysis can be delivered through fake/test Slack and ticket adapters.
- A completed Phase 5 analysis can be delivered to a real development Slack channel.
- A completed Phase 5 analysis can create a real development ticket in the selected platform.
- Delivery attempts are persisted with statuses, payloads, external IDs, and links.
- Re-running delivery does not create duplicate Slack messages or tickets.
- Incident APIs expose delivery status and links for the future Nuxt dashboard.
- Tests cover delivery behavior without calling real external systems.
- Documentation and local testing workflow explain both fake and real delivery modes.
