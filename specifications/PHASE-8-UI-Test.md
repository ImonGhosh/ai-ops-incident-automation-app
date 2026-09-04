# Phase 8 Local UI End-To-End Test

This is a compact runbook for testing the Phase 8 Nuxt dashboard against the local FastAPI backend, SQLite runtime, Grafana Cloud Loki, the demo order service, and terminal-run workers.

The UI must remain runtime-agnostic. Workers are started manually in terminals for this local test, but the product UI should present them only as background processing.

## 1. Clean Slate

Stop any running local processes first:

- `demo_order_service` FastAPI
- Grafana Alloy
- AI-Ops FastAPI backend
- Nuxt dashboard
- repository commit watcher worker
- repo sync worker
- Loki poll worker
- incident analysis worker
- incident delivery worker

From the AI-Ops backend directory, remove local runtime state only:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend

if (Test-Path .\runtime\backend.sqlite3) { Remove-Item -LiteralPath .\runtime\backend.sqlite3 -Force }

foreach ($path in '.\runtime\repos', '.\runtime\incidents', '.\runtime\tmp') {
  if (Test-Path $path) { Remove-Item -LiteralPath $path -Recurse -Force }
}
```

Do not delete `backend\.env` or `demo_order_service\observability\alloy\.env`.

## 2. Check Configuration

In `ai-ops-incident-automation-app\backend\.env`, verify:

```text
QUEUE_MODE=local
AGENT_RUNTIME=local
STORAGE_MODE=local
DATABASE_URL=sqlite:///./runtime/backend.sqlite3
RUNTIME_ROOT=./runtime
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
LOKI_USERNAME=<grafana-loki-user>
LOKI_TOKEN=<grafana-loki-token>
AGENT_MODEL_API_KEY=<required-for-real-analysis>
DELIVERY_MODE=fake
SLACK_DELIVERY_MODE=fake
TICKET_DELIVERY_MODE=fake
```

Use fake delivery unless intentionally testing real Slack or GitHub Issues.

In `demo_order_service\observability\alloy\.env`, verify the Alloy push URL and credentials are configured.

## 3. Start Local Services

Terminal 1, start the demo order service:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\demo_order_service\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Expected demo API URL:

```text
http://127.0.0.1:8000
```

Terminal 2, check and start Alloy:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\demo_order_service
.\observability\alloy\run-alloy.ps1 -CheckOnly
.\observability\alloy\run-alloy.ps1
```

Terminal 3, start the AI-Ops backend on `8001` because the demo service uses `8000`:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Terminal 4, start the Nuxt dashboard pointed at the AI-Ops backend:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\frontend
$env:NUXT_PUBLIC_API_BASE_URL="http://127.0.0.1:8001"
npm run dev
```

Open:

```text
http://127.0.0.1:3000
```

## 4. Initial UI Inspection

Open the dashboard and inspect:

- top status strip shows backend/system as reachable
- navigation contains `Setup`, `Repository`, `Detection`, `Incidents`, and `Metrics`
- `Development Mode` is hidden until the Dev Mode toggle is enabled
- no backend IDs, queue internals, or terminal-worker details appear in the main UI

## 5. Setup Screen

Go to `Setup`.

Create or confirm the GitHub repository connection:

- use the GitHub repo that the agent should inspect
- for demo-service testing, use the repo that contains `demo_order_service` if it is available on GitHub
- choose the correct default branch, usually `main`

Create or confirm the Loki connection:

- name: `Grafana Cloud Loki`
- base URL: `https://logs-prod-000.grafana.net`
- default query:

```logql
{service="demo-order-service", environment="local"}
```

Inspect:

- repository connection is present
- Loki connection is present
- delivery readiness shows fake or real mode clearly
- full workflow is not ready yet until repository sync succeeds

## 6. Repository Sync And Commit Watcher

Go to `Repository`.

Click `Re-sync repository`.

Inspect:

- sync state changes to queued or running
- repository snapshot is not shown as ready until the worker completes
- the main UI does not expose local worker instructions as product copy

Enable Dev Mode only to copy the latest repo sync job ID.

Go to `Development Mode` and copy the latest `repo_sync` job ID.

Terminal 5, process the queued repository sync job:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --job-id <repo_sync_job_id>
```

Return to `Repository` and refresh.

Inspect:

- latest sync status is completed
- current snapshot is available
- branch and commit metadata are shown
- setup readiness now treats repository context as available

Now validate automatic repository sync triggering.

The application currently supports one active repository connection. The repository commit watcher should inspect that configured repository, compare the remote branch head with the latest completed snapshot, and queue a normal `repo_sync` job only when sync is needed.

Terminal 6, run the repository commit watcher once:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --once
```

Inspect:

- if the repository is already current, worker JSON shows `status = current`
- no duplicate `repo_sync` job is created when the latest snapshot matches the remote branch head
- if no completed snapshot exists, worker JSON shows `status = sync_queued`
- if a new commit exists on the configured branch, worker JSON shows `status = sync_queued` and includes `sync_job_id`
- if a sync job is already queued or running, worker JSON shows `status = sync_already_active`

Optional focused override, using the repository ID copied from Development Mode:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --repository-id <repo_connection_id> --once
```

When the watcher queues a sync job, process that job with the existing repo sync worker:

```powershell
.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --job-id <repo_sync_job_id>
```

Return to `Repository` and refresh.

Inspect:

- latest sync status is completed
- current snapshot commit matches the commit detected by the watcher
- repository sync still appears in the UI as background automation

## 7. Generate Demo Errors

Terminal 7, generate finite error traffic:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\demo_order_service
python scripts\generate_traffic.py --base-url http://127.0.0.1:8000 --requests-per-minute 60 --error-rate 0.3 --duration-seconds 120
```

Optional local log check:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\demo_order_service\backend
Get-Content .\logs\demo-order-service.log -Tail 10
```

Optional Grafana Explore check:

```logql
{service="demo-order-service", environment="local", level="ERROR"}
```

## 8. Manual Detection

Go to `Detection`.

Use:

- Loki connection: `Grafana Cloud Loki`
- lookback: `5` to `15` minutes
- limit: `100`
- query:

```logql
{service="demo-order-service", environment="local", level="ERROR"}
```

- detection mode: `query_only`

Click `Run detection`.

Inspect:

- matched log count is greater than zero
- fingerprint count is greater than zero
- created or updated incidents are listed
- analysis is queued for newly detected incidents
- repeated runs over the same window update existing incidents instead of creating duplicates

## 9. Incident List

Go to `Incidents`.

Inspect:

- detected incident rows appear
- service and environment match `demo-order-service` and `local`
- severity, status, occurrence count, first seen, last seen, and delivery state are populated
- filters work for status, severity, service, environment, and delivery state

Open one incident detail page.

## 10. Analysis

Before running the worker, inspect the incident detail page:

- analysis section shows queued or pending state
- incident metadata and log evidence summary are visible
- manual retry/debug controls are present but not dominant

Terminal 8, process one queued analysis job:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.incident_analysis_worker --once
```

Refresh the incident detail page.

Inspect:

- analysis status is completed, or a clear failure state is shown
- summary, confidence, suspected root cause, evidence, recommended actions, Slack message, ticket title, and ticket body are displayed
- successful analysis queues delivery work

## 11. Delivery

Before running the worker, inspect:

- delivery section shows queued or pending state
- Slack and ticket targets are understandable without exposing secret values

Terminal 9, process one queued delivery job:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.incident_delivery_worker --once
```

Refresh the incident detail page.

Inspect:

- Slack delivery status is sent, skipped, or failed with a useful message
- ticket delivery status is sent, skipped, or failed with a useful message
- fake-mode links or real external links appear when available
- retry delivery works only as a debug/retry action

## 12. Metrics

Go to `Metrics`.

Inspect:

- detected incidents total
- incidents by severity
- incidents by status
- analysis completed and failed counts
- Slack notification count
- ticket count
- delivery failure count
- filters update charts and summary values cleanly

## 13. Development Mode Checks

Enable Dev Mode only for diagnostic inspection.

Go to `Development Mode`.

Inspect:

- runtime profile, queue mode, agent runtime, storage mode
- delivery modes
- readiness flags
- GitHub and Loki connection IDs
- latest job IDs, statuses, payloads, and errors
- worker model explains that workers are external background processors

Disable Dev Mode and confirm:

- `Development Mode` disappears from the main nav
- primary workflow screens remain useful

## 14. Optional Continuous Worker Mode

Use this variant when you want to watch the UI update while background processing runs continuously.

Start these after setup and repository sync are complete:

Repository commit watcher:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.repository_commit_watcher --interval-seconds 60
```

Repository sync worker:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.repo_sync_worker --loop --interval-seconds 10
```

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.incident_analysis_worker --loop --interval-seconds 10
```

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.incident_delivery_worker --loop --interval-seconds 10
```

Optional automated Loki polling, using IDs copied from Development Mode:

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\backend
.\.venv\Scripts\python.exe -m app.workers.loki_poll_worker `
  --log-connection-id <loki_connection_id> `
  --repository-connection-id <repo_connection_id> `
  --lookback-minutes 5 `
  --limit 100 `
  --detection-mode query_plus_heuristics `
  --interval-seconds 60 `
  --loop
```

With continuous workers running, push a new commit or generate demo errors and inspect that repository sync plus incidents progress through background automation without using manual retry buttons except for debugging.

## 15. Pass Criteria

The local UI test passes when:

- clean slate starts with no prior connections, jobs, incidents, or snapshots
- setup can create repository and Loki connections
- repository sync completes after running the repo sync worker
- repository commit watcher reports `current` when no new commit exists
- repository commit watcher queues a normal `repo_sync` job when a new commit exists
- repository commit watcher does not create duplicate sync jobs while one is queued or running
- demo errors reach Loki and detection finds them
- incident list and incident detail show the detected incident
- analysis completes after the analysis worker runs
- delivery completes, skips, or fails with clear status after the delivery worker runs
- metrics reflect the resulting incident, analysis, and delivery state
- Development Mode contains diagnostic details while the primary UI stays clean

## 16. Common Fixes

- If `/health` looks wrong, confirm the dashboard points to the AI-Ops backend on `8001`, not the demo service on `8000`.
- If CORS fails, add the Nuxt origin to `CORS_ALLOWED_ORIGINS` and restart the backend.
- If repo sync fails, confirm the GitHub connection points to a reachable public repository and branch.
- If the commit watcher queues nothing, confirm the remote branch has a newer commit than the latest completed snapshot and no sync job is already queued or running.
- If the commit watcher fails, confirm Git is installed, the repository URL is reachable, and the configured branch name is valid.
- If detection finds no logs, confirm Alloy is running and Grafana Explore shows matching logs for the same recent time window.
- If analysis fails, confirm `AGENT_MODEL_API_KEY` is set and the backend was restarted after `.env` changes.
- If delivery is skipped, confirm fake or real delivery mode is intentional.
