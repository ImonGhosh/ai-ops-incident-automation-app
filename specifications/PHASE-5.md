# Phase 5: Local Agent Runtime And Structured Analysis

## Objective

Build the first local incident analysis runtime for the AI-Ops backend using the PydanticAI framework.

Phase 4 already detects incidents from Grafana Cloud Loki, stores incident records in SQLite, writes raw log evidence to `runtime/incidents/{incident_id}/logs.json`, deduplicates repeated failures by fingerprint, and queues `incident_analysis` jobs. Phase 5 consumes those queued jobs and turns detection-level incident data into structured, evidence-backed root-cause analysis.

The phase should prove the analysis loop locally before the project moves to fake Slack and ticketing integrations in Phase 6 and AWS AgentCore deployment in Phase 10.

## Why This Phase Exists

The final product depends on more than detecting that an error happened. It needs a reliable analysis result that can be shown in the dashboard, sent to Slack, and used to create a ticket.

Before adding notifications or ticketing, the backend needs to reliably answer:

- What likely caused the incident?
- Which log records support that conclusion?
- Which repository files or config files are relevant?
- How severe is the incident after analysis?
- How confident is the system in the explanation?
- What should an operator or developer do next?
- Can the result be persisted and reused by later integrations?

Phase 5 establishes that local analysis contract.

## Target Local Architecture

```text
queued incident_analysis job
  -> local incident analysis worker
      -> LocalAgentRuntime
          -> PydanticAI agent
              -> incident logs from runtime/incidents/{incident_id}/logs.json
              -> guarded repository inspection tools
              -> latest successful repository snapshot
              -> limited repository metadata
          -> validated structured analysis output
      -> agent_runs row
      -> runtime/incidents/{incident_id}/analysis.json
      -> incident and job status updates
```

The local backend continues to run with:

- FastAPI through `uvicorn`.
- SQLite under `backend/runtime/backend.sqlite3`.
- `QUEUE_MODE=local` available for development without real SQS.
- Repository snapshots under `backend/runtime/repos`.
- Incident artifacts under `backend/runtime/incidents`.
- PydanticAI for local agent orchestration and structured result validation.

## Expected Outcome

At the end of Phase 5, the backend can process queued `incident_analysis` jobs for known demo app failures. For each successful analysis, it combines Loki log evidence with guarded repository context and produces a validated structured JSON result.

The result is persisted in:

- `agent_runs.output_json`
- `runtime/incidents/{incident_id}/analysis.json`

The related job and incident statuses are updated so Phase 6 can consume completed analyses for Slack and ticket creation.

## Current Backend Starting Point

The backend already has the important foundations:

- `Incident` records include title, service, environment, severity, status, fingerprint, log source ID, repository ID, timestamps, occurrence count, and summary.
- `Job` records include queued `incident_analysis` work.
- `AgentRun` table exists but is not yet populated.
- Queue message contract includes `incident.analysis.requested`.
- Loki detection writes raw evidence to `runtime/incidents/{incident_id}/logs.json`.
- Repository sync creates snapshots under `runtime/repos/{repo_id}/snapshots/{commit_sha}`.
- Repository inspection utilities already provide guarded file listing, file reading, text search, and metadata inspection.
- Existing repository guardrails block path traversal, binary reads, large files, excluded directories, and excluded files such as `.env`.

Phase 5 should build on these contracts instead of replacing the Phase 4 detection flow.

## Scope

### In Scope

- Add a small `AgentRuntime` interface.
- Implement `LocalAgentRuntime` using PydanticAI.
- Add Pydantic models for:
  - agent input
  - log evidence records
  - repository context
  - tool result payloads
  - structured analysis output
- Add an incident analysis service that:
  - loads the incident
  - loads `logs.json`
  - resolves the repository connection
  - resolves the latest successful repository snapshot
  - creates and updates an `AgentRun`
  - invokes the local runtime
  - persists `analysis.json`
  - updates job and incident status
- Add a local worker for queued `incident_analysis` jobs.
- Expose only guarded repository tools to the PydanticAI agent.
- Redact sensitive log fields before agent input.
- Enforce per-incident tool call and context limits.
- Validate final structured output with Pydantic.
- Mark analysis as low confidence when evidence is insufficient.
- Add focused tests with mocked PydanticAI/model behavior.
- Update backend README or local testing notebook with the Phase 5 workflow.

### Out Of Scope

- Slack delivery.
- Ticket creation.
- Nuxt dashboard implementation.
- AWS Lambda/API Gateway deployment.
- AWS AgentCore deployment.
- Automated remediation or pull request generation.
- Vector indexing or semantic code search.
- Multi-service incident correlation.
- Production Grafana alert webhooks.
- Long-term memory or cross-incident learning.

## PydanticAI Design Requirements

PydanticAI should be used inside the local runtime implementation, not spread throughout the backend control plane.

The backend should call an internal abstraction like:

```text
AgentRuntime.analyze_incident(input) -> IncidentAnalysisOutput
```

Recommended implementation shape:

```text
app/agents/
  runtime.py              # AgentRuntime protocol and shared runtime types
  local_runtime.py        # LocalAgentRuntime backed by PydanticAI
  models.py               # Pydantic input/output models
  tools.py                # guarded PydanticAI tool wrappers

app/services/
  incident_analysis_service.py

app/workers/
  incident_analysis_worker.py
```

The PydanticAI agent should receive a bounded analysis input and use tools for repository exploration. It should not receive unrestricted filesystem paths or direct database access.

The model provider should be configuration-driven so local development can use one provider while AWS deployment can use another. Do not hardcode provider credentials in code.

## AWS AgentCore Compatibility

Using PydanticAI locally is compatible with the later AgentCore plan if Phase 5 keeps a clean runtime boundary.

The intended future shape is:

```text
FastAPI backend
  -> AgentRuntime interface
      -> LocalAgentRuntime using PydanticAI
      -> AWSAgentCoreRuntime
          -> invokes AgentCore-hosted entrypoint
              -> PydanticAI agent or equivalent agent implementation
```

Phase 5 should therefore avoid coupling API routes, job services, or persistence code directly to PydanticAI. The PydanticAI-specific code should live behind `LocalAgentRuntime`. In Phase 10, the same analysis contract can be hosted behind an AgentCore entrypoint, and the backend can invoke it through `AWSAgentCoreRuntime`.

## Required Analysis Output

The final persisted analysis must match this contract:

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

### Field Requirements

- `incident_id`: Must match the incident being analyzed.
- `summary`: Short operator-facing explanation.
- `severity`: One of `low`, `medium`, `high`, or `critical`.
- `confidence`: Number between `0.0` and `1.0`.
- `suspected_root_cause`: Concrete likely cause, or a low-confidence explanation when evidence is incomplete.
- `evidence`: Must include at least one log evidence item. Code/config evidence should be included when repository context supports it.
- `recommended_actions`: Practical next steps for a developer or operator.
- `slack_message`: Short message suitable for Phase 6 Slack delivery.
- `ticket_title`: Concise title suitable for ticket creation.
- `ticket_body`: Detailed ticket-ready incident analysis.

## Guardrails

- Read-only access to repository snapshots.
- No direct filesystem access from the agent.
- No production secrets in agent context.
- Redact sensitive log fields before model input.
- Do not expose `.env` files or credentials.
- Limit retained log records passed to the agent.
- Limit file reads per incident.
- Limit search calls per incident.
- Limit search results per call.
- Limit file size for tool reads.
- Require final answers to cite log evidence and, when available, code/config evidence.
- Use Pydantic validation for final output.
- Persist low-confidence analysis when the runtime completed but evidence was insufficient.
- Mark jobs failed only for runtime, validation, persistence, or missing-required-artifact failures.

## Status Model

Use existing job and incident statuses where possible.

Recommended transitions:

```text
Job: queued -> running -> completed
Job: queued -> running -> failed

Incident: queued -> analyzing -> analysis_completed
Incident: queued -> analyzing -> failed
```

`AgentRun` should track:

- `runtime`: `local`
- `status`: `running`, `completed`, or `failed`
- `input_json`: sanitized and bounded input metadata
- `output_json`: validated structured analysis
- `error_message`: failure reason when analysis fails
- timestamps for creation, start, and completion

## Failure Handling

Phase 5 should handle these cases explicitly:

- Incident does not exist.
- Job does not exist.
- Job is not an `incident_analysis` job.
- Incident has no `logs.json`.
- `logs.json` is invalid JSON.
- Incident has no repository connection.
- Repository connection exists but has no successful snapshot.
- Repository snapshot path is missing from disk.
- PydanticAI/model call fails.
- Tool call limit is exhausted.
- Final output fails Pydantic validation.
- Analysis output incident ID does not match the requested incident.

Missing logs, invalid logs, missing snapshots, runtime errors, and validation failures should fail the job. Insufficient evidence after a successful runtime call should produce a completed low-confidence analysis.

## API And Local Worker Expectations

The minimum required path is a local worker that can process queued analysis jobs from SQLite in `QUEUE_MODE=local`.

Recommended worker commands:

```text
python -m app.workers.incident_analysis_worker --once
python -m app.workers.incident_analysis_worker --loop --interval-seconds 10
python -m app.workers.incident_analysis_worker --job-id {job_id}
```

Recommended optional API additions:

- `POST /api/v1/incidents/{incident_id}/analyze`
- `GET /api/v1/incidents/{incident_id}/analysis`
- `GET /api/v1/agent-runs/{agent_run_id}`

Do not block Phase 5 on dashboard-specific APIs. Add only the endpoints needed to validate local backend behavior cleanly.

## Task List

### 1. Dependency And Configuration

- Add PydanticAI dependency to backend requirements.
- Add model/provider configuration through `.env` settings.
- Add configurable limits for agent log records, tool calls, search results, and file read size.
- Document required local environment variables.

### 2. Analysis Models

- Add Pydantic models for `IncidentAnalysisInput`.
- Add Pydantic models for sanitized log evidence.
- Add Pydantic models for repository snapshot context.
- Add Pydantic models for analysis evidence items.
- Add Pydantic model for `IncidentAnalysisOutput`.
- Add validators for severity, confidence range, non-empty evidence, and matching incident ID.

### 3. Artifact Loading And Redaction

- Add helper to resolve `runtime/incidents/{incident_id}/logs.json`.
- Add helper to write `runtime/incidents/{incident_id}/analysis.json`.
- Add safe JSON loading with clear errors.
- Add log redaction for likely secrets, tokens, credentials, emails if needed, and high-risk headers.
- Add truncation for excessive log records and large log bodies.

### 4. Runtime Interface

- Define `AgentRuntime` protocol.
- Define runtime error types.
- Define input and output contracts independent of PydanticAI internals.
- Add `LocalAgentRuntime` implementation.

### 5. PydanticAI Agent And Tools

- Create the PydanticAI agent.
- Define system instructions for evidence-backed incident analysis.
- Register guarded tools for listing files.
- Register guarded tools for reading files.
- Register guarded tools for text search.
- Register guarded tools for repository metadata inspection.
- Track tool call counts and reject calls above configured limits.
- Ensure tool outputs use repository-relative paths only.
- Add Tenacity retry with exponential backoff for transient LLM provider
  failures such as timeouts, rate limits, and temporary server errors.

### 6. Incident Analysis Service

- Load and validate the job.
- Load and validate the incident.
- Create an `AgentRun` row.
- Mark job running.
- Mark incident analyzing.
- Resolve repository snapshot.
- Build sanitized analysis input.
- Invoke `AgentRuntime`.
- Validate output.
- Persist `analysis.json`.
- Persist `AgentRun.output_json`.
- Mark job completed.
- Mark incident `analysis_completed`.
- On failure, mark job failed, mark agent run failed, and mark incident failed where appropriate.

### 7. Local Worker

- Add one-shot worker mode.
- Add loop mode.
- Add job-id-specific mode.
- Process only queued `incident_analysis` jobs.
- Avoid reprocessing completed jobs.
- Log clear success and failure summaries.

### 8. API Support

- Add minimal endpoint to trigger or inspect analysis if needed for local validation.
- Add response schema for analysis output if exposing analysis through API.
- Keep API behavior consistent with existing error response style.

### 9. Tests

- Test analysis output model validation.
- Test redaction and truncation.
- Test missing incident failure.
- Test missing `logs.json` failure.
- Test missing repository snapshot failure.
- Test successful analysis with mocked runtime.
- Test low-confidence analysis is persisted as completed.
- Test invalid runtime output fails the job.
- Test worker processes queued jobs.
- Test worker ignores non-analysis jobs.
- Test guarded tools enforce path and call limits.
- Run the full backend test suite.

### 10. Documentation And Local Validation

- Update backend README with Phase 5 setup.
- Update `local_testing.ipynb` or add equivalent workflow notes.
- Document how to process queued jobs locally.
- Document where to inspect `analysis.json`.
- Validate against at least one existing Phase 4 incident from `runtime/incidents`.
- Validate against at least one controlled demo error after fresh Loki detection.

## Validation Checklist

Phase 5 is complete when:

- A queued `incident_analysis` job can be processed locally.
- The worker creates an `AgentRun`.
- The worker reads `logs.json`.
- The worker resolves the latest successful repository snapshot.
- The PydanticAI agent can use guarded repository tools.
- The final output validates against `IncidentAnalysisOutput`.
- `analysis.json` is written under the incident artifact directory.
- `agent_runs.output_json` contains the same structured analysis.
- The job status becomes `completed`.
- The incident status becomes `analysis_completed`.
- Missing required artifacts produce clear failed jobs.
- Low-confidence but valid analysis is persisted.
- Tests cover the service, runtime boundary, worker, redaction, and guardrails.

## Notes For Later Phases

Phase 6 should consume `slack_message`, `ticket_title`, and `ticket_body` from the persisted analysis.

Phase 7 should expose the structured analysis in the Nuxt dashboard.

Phase 10 should keep the same analysis contract and replace local execution with `AWSAgentCoreRuntime`. The PydanticAI agent can remain behind the runtime boundary if it packages cleanly for AgentCore, or the implementation can be swapped while preserving the same input/output contract.
