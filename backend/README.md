# AI-Ops Incident Backend

Local FastAPI control plane for the AI-Ops incident automation system.

This backend currently supports:

- health, readiness, and version endpoints
- runtime profile/status endpoint for dashboard mode display
- setup/workflow readiness endpoint for dashboard setup state
- SQLite-backed persistence
- GitHub repository connection records
- Loki log source connection records
- SQS-backed job message adapter
- repository sync job creation
- local repository sync worker
- local repository commit watcher worker
- local repository snapshot inspection utilities
- manual incident trigger job creation
- Grafana Cloud Loki range queries
- generic Loki log normalization for JSON, logfmt-style, and plain-text logs
- incident detection by LogQL query plus optional generic failure heuristics
- deterministic incident fingerprinting and deduplication
- incident log evidence storage under `runtime/incidents`
- Loki detection API and local polling worker
- incident and job read APIs
- local PydanticAI incident analysis runtime
- guarded repository tools for agent code inspection
- incident analysis worker and analysis API endpoints
- structured root-cause analysis persisted to SQLite and `analysis.json`
- Slack and ticket delivery adapters with fake-mode defaults
- GitHub Issues ticket delivery for local real-mode testing
- incident delivery worker and manual delivery API
- delivery records with idempotency and retry metadata
- incident list/detail responses with delivery status and links
- focused pytest coverage with mocked queue behavior

It does not yet expose a Nuxt dashboard or deploy to AWS.

## Prerequisites

- Python 3.11+
- `uv`
- AWS credentials only if using real AWS SQS locally

No AWS credentials are required for the test suite.

## Create Environment

From the app root:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app
uv venv backend/.venv
backend/.venv/Scripts/Activate.ps1
uv pip install -r backend/requirements.txt
```

For development and tests:

```powershell
uv pip install -r backend/requirements-dev.txt
```

If the virtual environment is not activated, install with an explicit Python path:

```powershell
uv pip install -r backend/requirements-dev.txt --python backend/.venv/Scripts/python.exe
```

## Configure Environment

Create a local `.env` file:

```powershell
Copy-Item backend/.env.example backend/.env
```

Default local values:

```text
APP_NAME=ai-ops-incident-backend
APP_ENV=local
QUEUE_MODE=local
AGENT_RUNTIME=local
STORAGE_MODE=local
API_VERSION=v1
APP_VERSION=0.1.0
DATABASE_URL=sqlite:///./runtime/backend.sqlite3
RUNTIME_ROOT=./runtime
AWS_REGION=us-east-1
SQS_QUEUE_URL=
SQS_ENDPOINT_URL=
LOG_LEVEL=INFO
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
LOKI_USERNAME=
LOKI_TOKEN=
LOKI_QUERY_TIMEOUT_SECONDS=10
LOKI_MAX_QUERY_WINDOW_MINUTES=15
LOKI_DEFAULT_LOOKBACK_MINUTES=5
LOKI_DEFAULT_LIMIT=100
LOKI_MAX_LIMIT=1000
INCIDENT_EVIDENCE_MAX_RECORDS=100
AGENT_MODEL_PROVIDER=openai
AGENT_MODEL_NAME=gpt-5-mini
AGENT_MODEL_API_KEY=
AGENT_MAX_LOG_RECORDS=20
AGENT_MAX_TOOL_CALLS=20
AGENT_MAX_SEARCH_RESULTS=50
AGENT_MAX_FILE_READ_BYTES=200000
AGENT_MODEL_MAX_RETRIES=3
AGENT_MODEL_RETRY_BASE_SECONDS=1
AGENT_MODEL_RETRY_MAX_SECONDS=10
DELIVERY_MODE=fake
SLACK_DELIVERY_MODE=fake
TICKET_DELIVERY_MODE=fake
SLACK_BOT_TOKEN=
SLACK_CHANNEL_ID=
TICKET_PROVIDER=github
TICKET_BASE_URL=
TICKET_PROJECT_KEY=
TICKET_REPOSITORY=
TICKET_API_TOKEN=
```

The `.env` file is ignored and should not be committed.

`LOKI_USERNAME` and `LOKI_TOKEN` are used for Grafana Cloud Loki query access. They should be copied from the same Grafana Cloud Loki credentials used by the demo service Alloy setup, but stored in the backend `.env` separately. Do not read credentials directly from `demo_order_service/observability/alloy/.env` in backend code.

`QUEUE_MODE`, `AGENT_RUNTIME`, and `STORAGE_MODE` describe the active backend runtime. For local dashboard work, use `QUEUE_MODE=local`, `AGENT_RUNTIME=local`, and `STORAGE_MODE=local`. Set `QUEUE_MODE=sqs` only when testing real AWS SQS or LocalStack delivery. `GET /api/v1/runtime/status` exposes this runtime state for the dashboard, and `GET /api/v1/setup/status` combines it with connection, sync, and delivery readiness without returning raw secrets.

`AGENT_MODEL_PROVIDER`, `AGENT_MODEL_NAME`, and `AGENT_MODEL_API_KEY` configure the Phase 5 local PydanticAI runtime. The default provider and model are placeholders for local development and can be changed without code changes. `AGENT_MAX_LOG_RECORDS`, `AGENT_MAX_TOOL_CALLS`, `AGENT_MAX_SEARCH_RESULTS`, and `AGENT_MAX_FILE_READ_BYTES` bound the amount of incident evidence and repository context available to each analysis run. `AGENT_MODEL_MAX_RETRIES`, `AGENT_MODEL_RETRY_BASE_SECONDS`, and `AGENT_MODEL_RETRY_MAX_SECONDS` control Tenacity retry and exponential backoff for transient model-provider failures.

`DELIVERY_MODE`, `SLACK_DELIVERY_MODE`, and `TICKET_DELIVERY_MODE` configure delivery mode. Defaults are `fake` so tests and local dry runs do not send external messages. Set a mode to `real` only when exercising real development integrations. Channel-specific modes override `DELIVERY_MODE`, so you can test real Slack while keeping tickets fake, or the reverse.

For real Slack delivery:

```text
SLACK_DELIVERY_MODE=real
SLACK_BOT_TOKEN=xoxb-...
SLACK_CHANNEL_ID=C0123456789
```

The Slack bot must be installed in the workspace and invited to the target channel. The adapter uses `chat.postMessage` and stores the Slack channel/timestamp plus permalink in `delivery_records`.

For real GitHub Issues delivery:

```text
TICKET_DELIVERY_MODE=real
TICKET_PROVIDER=github
TICKET_REPOSITORY=owner/repo
TICKET_API_TOKEN=github_pat_or_classic_token
TICKET_BASE_URL=
TICKET_PROJECT_KEY=
```

`TICKET_API_TOKEN` needs permission to create issues in `TICKET_REPOSITORY`. For GitHub, `TICKET_BASE_URL` is optional and defaults to `https://api.github.com`; `TICKET_PROJECT_KEY` is not used.

Do not commit real tokens. Restart the backend after changing `backend/.env`.

`CORS_ALLOWED_ORIGINS` is a comma-separated list of browser origins allowed to call the backend. The defaults allow the local Nuxt development server on `http://localhost:3000` and `http://127.0.0.1:3000`. Add any alternate local Nuxt port if the dev server chooses a different port.

## SQLite

The backend initializes SQLite automatically on startup.

Default database path:

```text
runtime/backend.sqlite3
```

This path is relative to the backend process working directory. For local development, start Uvicorn from `backend/` so the API, worker, notebook, and SQLite inspection all use:

```text
backend/runtime/backend.sqlite3
```

The database and runtime folders are local artifacts and ignored by source control.

## Runtime Directories

The backend creates these directories on startup:

```text
runtime/repos
runtime/incidents
runtime/tmp
```

They are local workspace directories:

- `runtime/repos`: local repository worktrees and commit snapshots
- `runtime/incidents`: incident evidence and analysis artifacts
- `runtime/tmp`: temporary job files

Repository sync creates this layout:

```text
runtime/
  repos/
    {repo_id}/
      work/
      snapshots/
        {commit_sha}/
      current
```

- `work`: mutable Git worktree used internally for clone/fetch/checkout.
- `snapshots/{commit_sha}`: commit-addressed repository contents, excluding `.git`.
- `current`: JSON reference to the latest successful snapshot.

## Queue Configuration

When `QUEUE_MODE=local`, repository sync and incident analysis requests create queued jobs but skip real SQS delivery. The backend stores a local message ID such as `local-repo.sync.requested-{job_id}`. This is the recommended setting for notebook-driven local development.

Set `QUEUE_MODE=sqs` before testing real SQS or LocalStack delivery.

For real AWS SQS, set:

```text
AWS_REGION=us-east-1
SQS_QUEUE_URL=https://sqs.us-east-1.amazonaws.com/{account_id}/{queue_name}
SQS_ENDPOINT_URL=
```

For LocalStack SQS, set:

```text
AWS_REGION=us-east-1
SQS_QUEUE_URL=http://sqs.us-east-1.localhost.localstack.cloud:4566/000000000000/{queue_name}
SQS_ENDPOINT_URL=http://localhost:4566
```

Tests do not use real SQS. They use fake queue services.

## Grafana Cloud Loki Configuration

The backend queries the existing Grafana Cloud Loki setup created for the demo order service. The demo service writes structured logs to:

```text
demo_order_service/backend/logs/demo-order-service.log
```

Grafana Alloy ships that file to Grafana Cloud Loki from:

```text
demo_order_service/observability/alloy/demo-order-service.alloy
```

Validate the Alloy environment without printing secrets:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\demo_order_service
.\observability\alloy\run-alloy.ps1 -CheckOnly
```

The backend should query the Grafana Cloud Loki query endpoint, not the Alloy push endpoint. If the Alloy push URL is:

```text
https://logs-prod-000.grafana.net/loki/api/v1/push
```

create the backend Loki connection with this base URL:

```text
https://logs-prod-000.grafana.net
```

The backend Loki client will call:

```text
{base_url}/loki/api/v1/query_range
```

Use backend `.env` values for query authentication:

```text
LOKI_USERNAME=000000
LOKI_TOKEN=glc_xxx
```

Loki query safety defaults:

```text
LOKI_QUERY_TIMEOUT_SECONDS=10
LOKI_MAX_QUERY_WINDOW_MINUTES=15
LOKI_DEFAULT_LOOKBACK_MINUTES=5
LOKI_DEFAULT_LIMIT=100
LOKI_MAX_LIMIT=1000
INCIDENT_EVIDENCE_MAX_RECORDS=100
```

Do not commit real values. Automated tests should mock Loki responses and must not require Grafana Cloud credentials.

Useful LogQL validation queries for the existing demo stream:

```logql
{service="demo-order-service", environment="local"}
```

```logql
{service="demo-order-service", environment="local", level="ERROR"}
```

The backend detection logic should not depend on `level`, `error_category`, or any demo-specific label. Broad queries should remain supported so logs from other Loki-connected applications can be handled.

### Detection Modes

Loki incident detection supports two modes:

- `query_only`: every log returned by the LogQL query is treated as incident evidence. Use this when the query already filters to incident-worthy logs, such as `level="ERROR"`.
- `query_plus_heuristics`: the LogQL query returns candidate logs, then the backend keeps only failure-like records based on semantic severity/error fields and token-aware message terms such as `exception`, `failed`, `timeout`, `panic`, `fatal`, or `critical`.

For the demo stream, a broad local validation query is:

```logql
{service="demo-order-service", environment="local"}
```

with:

```text
detection_mode=query_plus_heuristics
```

For cleaner validation focused only on demo errors, use:

```logql
{service="demo-order-service", environment="local", level="ERROR"}
```

with:

```text
detection_mode=query_only
```

## Run Backend

From the backend directory:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

OpenAPI docs:

```text
http://127.0.0.1:8000/docs
```

If `demo_order_service` is already using port `8000`, run the AI-Ops backend on another port:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

## Basic Checks

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/ready
Invoke-RestMethod http://127.0.0.1:8000/version
Invoke-RestMethod http://127.0.0.1:8000/api/v1/runtime/status
Invoke-RestMethod http://127.0.0.1:8000/api/v1/setup/status
```

## Example API Calls

Create a GitHub connection:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/connections/github `
  -ContentType "application/json" `
  -Body '{"name":"Demo Order Service","owner":"local","repo":"demo_order_service","default_branch":"main"}'
```

List GitHub connections:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/connections/github
```

Create a Loki connection:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/connections/loki `
  -ContentType "application/json" `
  -Body '{"name":"Grafana Cloud Loki","base_url":"https://logs-prod-000.grafana.net","default_query":"{service=\"demo-order-service\", environment=\"local\"}","environment":"local"}'
```

Request repository sync:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/repos/{repo_id}/sync
```

This queues a `repo.sync.requested` message and returns a `job_id`.

Process the queued sync job locally from the backend directory:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.venv\Scripts\python.exe -m app.workers.repo_sync_worker --job-id {job_id}
```

Process the next queued sync job without copying a job ID:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --once
```

Continuous repo sync worker mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --loop --interval-seconds 10
```

Successful local sync creates:

```text
runtime/repos/{repo_id}/work
runtime/repos/{repo_id}/snapshots/{commit_sha}
runtime/repos/{repo_id}/current
```

Manual incident trigger:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/incidents/manual-trigger `
  -ContentType "application/json" `
  -Body '{"title":"Manual demo incident","service_name":"demo-order-service","environment":"local","severity":"medium","repository_connection_id":"{repo_id}","log_connection_id":"{log_connection_id}","summary":"Placeholder incident created from manual trigger."}'
```

This queues an `incident.analysis.requested` message. It does not query Loki or run an agent.

Run Loki-backed detection:

```powershell
$end = (Get-Date).ToUniversalTime()
$start = $end.AddMinutes(-5)

Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/incidents/detect/loki `
  -ContentType "application/json" `
  -Body (@{
    log_connection_id = "{log_connection_id}"
    repository_connection_id = "{repo_id}"
    query = "{service=`"demo-order-service`", environment=`"local`", level=`"ERROR`"}"
    start = $start.ToString("o")
    end = $end.ToString("o")
    limit = 100
    detection_mode = "query_only"
  } | ConvertTo-Json)
```

Example response:

```json
{
  "created_incident_ids": ["uuid"],
  "updated_incident_ids": [],
  "analysis_job_ids": ["uuid"],
  "matched_log_count": 1,
  "fingerprint_count": 1
}
```

Read incidents:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/incidents
Invoke-RestMethod http://127.0.0.1:8000/api/v1/incidents/{incident_id}
```

Read job:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/jobs/{job_id}
```

Analyze an incident through the API:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/incidents/{incident_id}/analyze
```

Read the persisted analysis:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/incidents/{incident_id}/analysis
```

Deliver a completed analysis manually:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/incidents/{incident_id}/deliver `
  -ContentType "application/json" `
  -Body '{"deliver_slack":true,"deliver_ticket":true,"force_retry":false}'
```

Read a persisted delivery record:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/deliveries/{delivery_id}
```

Repository inspection after a successful sync:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/repos/{repo_id}/snapshots/current/files
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/repos/{repo_id}/snapshots/current/files?path=backend/app"
Invoke-RestMethod http://127.0.0.1:8000/api/v1/repos/{repo_id}/snapshots/current/files/README.md
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/repos/{repo_id}/snapshots/current/search?q=def&max_results=100"
Invoke-RestMethod http://127.0.0.1:8000/api/v1/repos/{repo_id}/snapshots/current/inspect
Invoke-RestMethod http://127.0.0.1:8000/api/v1/repos/{repo_id}/snapshots/{commit_sha}/inspect
```

## Local Repository Sync Smoke Test

Use this sequence to validate Phase 3 locally against a public GitHub repository.

1. Start the backend from `backend/`.
2. Create a GitHub connection.
3. Request a repository sync job.
4. Process that job locally with the worker.
5. Confirm job status, runtime files, and inspection endpoints.

Example:

```powershell
$connection = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/connections/github `
  -ContentType "application/json" `
  -Body '{"name":"Backend Repo","owner":"{owner}","repo":"{repo}","default_branch":"main"}'

$sync = Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/repos/$($connection.id)/sync"

.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --job-id $sync.job_id

Invoke-RestMethod "http://127.0.0.1:8000/api/v1/jobs/$($sync.job_id)"
Get-ChildItem "runtime/repos/$($connection.id)" -Recurse -Depth 3
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/repos/$($connection.id)/snapshots/current/inspect"
```

For notebook-driven testing, use:

```text
backend/local_testing.ipynb
```

The notebook includes cells for API sync, direct local sync processing, repository inspection endpoints, Grafana Cloud Loki probing, Loki detection API testing, incident analysis, Slack/GitHub delivery smoke testing, runtime evidence inspection, SQLite table inspection, and a guarded local table cleanup cell.

## Local Repository Commit Watcher Smoke Test

Use this sequence to validate automatic repository sync triggering for the single configured repository.

The commit watcher does not clone or fetch repository contents itself. It checks the configured branch head with Git, compares it with the latest completed snapshot, and queues a normal `repo_sync` job when sync is needed. The existing repo sync worker still processes the queued job.

1. Start the backend from `backend/`.
2. Create or reuse one configured GitHub repository connection.
3. Run the commit watcher once to check the active repository.
4. If the watcher queues a sync job, process that job with the repo sync worker.
5. Push a new commit to the configured branch.
6. Run the watcher again, or run it in polling mode.
7. Confirm a new `repo_sync` job is queued and the repository snapshot updates after the sync worker runs.

One-shot mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --once
```

Focused repository override for local testing:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --repository-id {repo_id} --once
```

Polling mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --interval-seconds 60
```

Run this beside the continuous repo sync worker when you want new commits to be detected and synced without manually copying job IDs:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --loop --interval-seconds 10
```

Scripted polling check:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --interval-seconds 60 --max-iterations 3
```

The worker prints JSON for each scan, including status, repository ID/name, branch, latest snapshot commit, remote commit, queued sync job ID, active sync job ID, and any error message.

## Local Loki Detection Smoke Test

Use this sequence to validate Phase 4 locally.

1. Start `demo_order_service` on one port, for example `8000`.
2. Start Alloy from `demo_order_service/observability/alloy/run-alloy.ps1`.
3. Trigger a demo error and confirm it appears in Grafana Cloud Explore.
4. Start the AI-Ops backend, for example on `8001` if the demo app uses `8000`.
5. Create or reuse GitHub and Loki connection records.
6. Sync the repository and process the sync job locally.
7. Call `POST /api/v1/incidents/detect/loki`.
8. Confirm `incidents`, `jobs`, and `runtime/incidents/{incident_id}/logs.json`.

Local poll worker alternative:

```powershell
.\.venv\Scripts\python.exe -m app.workers.loki_poll_worker `
  --log-connection-id {log_connection_id} `
  --repository-connection-id {repo_id} `
  --lookback-minutes 5
```

Loop mode for repeated local polling:

```powershell
.\.venv\Scripts\python.exe -m app.workers.loki_poll_worker `
  --log-connection-id {log_connection_id} `
  --repository-connection-id {repo_id} `
  --lookback-minutes 5 `
  --interval-seconds 60 `
  --loop
```

## Local Incident Analysis Smoke Test

Use this sequence after a repository sync and Loki detection have created at least one queued `incident_analysis` job.

1. Confirm `AGENT_MODEL_PROVIDER`, `AGENT_MODEL_NAME`, and `AGENT_MODEL_API_KEY` are set in `backend/.env`.
2. Confirm the incident has `runtime/incidents/{incident_id}/logs.json`.
3. Process a queued analysis job locally with the worker or call the analysis API.
4. Inspect the incident status, job status, `agent_runs`, and `runtime/incidents/{incident_id}/analysis.json`.

Worker one-shot mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.incident_analysis_worker --once
```

Worker job-specific mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.incident_analysis_worker --job-id {job_id}
```

Loop mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.incident_analysis_worker --loop --interval-seconds 10
```

API-driven mode:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/incidents/{incident_id}/analyze
```

Successful analysis writes:

```text
runtime/incidents/{incident_id}/analysis.json
```

and stores the same structured output in `agent_runs.output_json`.

Successful analysis also creates or reuses a queued `incident_delivery` job so a delivery worker can process it later.

## Local Incident Delivery Smoke Test

Use this sequence after an incident has `status=analysis_completed` and `runtime/incidents/{incident_id}/analysis.json` exists.

1. Keep fake mode for a dry run, or set Slack/GitHub real-mode variables in `backend/.env` and restart the backend.
2. Call `POST /api/v1/incidents/{incident_id}/deliver`.
3. Confirm `delivery_records` contains Slack and ticket rows.
4. Confirm `GET /api/v1/incidents/{incident_id}` includes `delivery_state`.
5. Confirm `GET /api/v1/deliveries/{delivery_id}` returns the individual delivery record.

Fake mode example:

```text
DELIVERY_MODE=fake
SLACK_DELIVERY_MODE=fake
TICKET_DELIVERY_MODE=fake
SLACK_CHANNEL_ID=CLOCALTEST
TICKET_PROVIDER=github
TICKET_REPOSITORY=owner/repo
```

API-driven delivery:

```powershell
$delivery = Invoke-RestMethod `
  -Method Post `
  -Uri http://127.0.0.1:8000/api/v1/incidents/{incident_id}/deliver `
  -ContentType "application/json" `
  -Body '{"deliver_slack":true,"deliver_ticket":true,"force_retry":false}'

$delivery.deliveries
Invoke-RestMethod http://127.0.0.1:8000/api/v1/incidents/{incident_id}
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/deliveries/$($delivery.deliveries[0].id)"
```

Worker-driven delivery is also available for queued `incident_delivery` jobs:

```powershell
.\.venv\Scripts\python.exe -m app.workers.incident_delivery_worker --once
.\.venv\Scripts\python.exe -m app.workers.incident_delivery_worker --job-id {job_id}
.\.venv\Scripts\python.exe -m app.workers.incident_delivery_worker --loop --interval-seconds 10
```

Delivery is idempotent for the same incident, delivery target, and analysis output hash. Repeating the API call with `force_retry=false` reuses already sent records instead of creating duplicate Slack messages or tickets. Use `force_retry=true` only when intentionally retrying a failed/skipped attempt.

## Incident Evidence And Deduplication

Loki detection writes evidence under:

```text
runtime/incidents/{incident_id}/logs.json
```

The file contains:

- incident ID
- fingerprint
- source metadata: provider, log connection ID, LogQL query, start, and end
- normalized records
- raw Loki labels and raw log values

Repeated detections are deduplicated by deterministic incident fingerprint. If the same fingerprint already exists, the backend updates the existing incident only when new evidence records are found. Repeated identical polling windows should not create duplicate incidents or duplicate analysis jobs.

`incident.summary` is a short detection-level hint. The Phase 5 analysis runtime reads `logs.json` plus the repository snapshot and stores the root-cause analysis separately in `analysis.json` and `agent_runs.output_json`.

## Troubleshooting Loki Detection

- If `/health` returns 404, verify you are calling the AI-Ops backend, not `demo_order_service`. The docs page should show `ai-ops-incident-backend`.
- If the demo app uses port `8000`, run the AI-Ops backend on `8001` and set notebook `BACKEND_BASE_URL = "http://127.0.0.1:8001"`.
- If Loki detection returns no incidents, confirm Grafana Explore shows matching logs for the same time range and query.
- Use `query_only` with a narrow query like `{service="demo-order-service", environment="local", level="ERROR"}`.
- Use `query_plus_heuristics` with broad queries when you want the backend to filter failure-like records.
- Confirm the Loki connection `base_url` is the query base URL, for example `https://logs-prod-000.grafana.net`, not `/loki/api/v1/push`.
- Confirm `LOKI_USERNAME` and `LOKI_TOKEN` are configured in backend `.env`.
- Confirm `LOKI_MAX_QUERY_WINDOW_MINUTES` is large enough for the request window.

## Limitations And Next Steps

- Repository sync currently supports public GitHub HTTPS clone URLs derived from `owner/repo`.
- Private repository credentials, GitHub App installation, and OAuth are not implemented yet.
- `QUEUE_MODE=local` skips real SQS delivery and stores local message IDs. Use `QUEUE_MODE=sqs` when testing real AWS SQS or LocalStack.
- Inspection endpoints are read-only and enforce path, exclusion, file-size, binary-file, and result-limit guardrails.
- Search returns up to `max_results` matches; broad queries should pass a practical `max_results` value.
- Loki detection is query-driven and intentionally generic, but it is not a production alerting/suppression system yet.
- Incident analysis depends on a configured LLM provider API key unless tests inject a mocked runtime.
- Delivery currently supports Slack and GitHub Issues. Jira/Linear are configuration placeholders, not implemented adapters.
- The Nuxt UI and AWS deployment remain later phases.

## Run Tests

From the backend directory:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.venv\Scripts\python.exe -m pytest --basetemp runtime\pytest-temp -p no:cacheprovider tests -q
```

Expected successful output:

```text
... passed
```

For verbose output:

```powershell
.venv\Scripts\python.exe -m pytest --basetemp runtime\pytest-temp -p no:cacheprovider tests -vv
```

The tests use temporary SQLite databases, fake queue services, and mocked or fake delivery adapters. They do not require AWS credentials, real SQS, LocalStack, Loki, Slack credentials, GitHub credentials, or the demo order service.

## Current Backend Capabilities

Implemented:

- backend app skeleton
- configuration layer
- runtime directory management
- SQLite database layer
- core database models
- Pydantic schemas
- connection APIs
- SQS queue adapter
- job service
- repository sync job API and local sync worker
- repository commit watcher worker for automatic sync triggering
- repository snapshot inspection utilities
- Loki query client
- log normalization
- incident fingerprinting and deduplication
- incident evidence storage
- Loki detection API
- local Loki polling worker
- local PydanticAI incident analysis runtime
- guarded PydanticAI repository tools
- incident analysis service, worker, and API endpoints
- structured analysis persistence in `agent_runs.output_json` and `runtime/incidents/{incident_id}/analysis.json`
- automatic delivery job creation after successful analysis
- incident delivery service, worker, and API endpoints
- fake Slack/ticket adapters and real Slack/GitHub Issues adapters
- delivery idempotency through `delivery_records`
- dashboard-ready incident delivery state
- manual incident trigger API
- incident and job read APIs
- tests
- local usage documentation

Deferred to later phases:

- Nuxt frontend
- AWS deployment
