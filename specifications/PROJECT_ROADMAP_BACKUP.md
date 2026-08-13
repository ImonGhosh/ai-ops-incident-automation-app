# AI-Ops Incident Automation Project Roadmap

## Project Intent

This project aims to build an AI-assisted production incident automation system that can work with a GitHub repository and a production-like log source.

At a high level, the app will maintain a RAG knowledge base for a target repository, monitor incoming logs, detect error conditions, and start an automated investigation flow. When an issue is detected, an agent should use the log details and repository context to produce:

- A short incident summary suitable for Slack.
- A more detailed root cause analysis suitable for a ticket.
- An urgency or severity level.
- Links and traceability between the dashboard, Slack message, and ticketing platform.

The intended user experience is that an operator monitors a dashboard, sees newly detected issues, reviews the initial AI-generated context, and follows links to Slack or the ticketing system for collaboration and follow-up.

The long-term goal is for the system to be adaptable to different repository and log endpoint combinations, while the first implementation will use a controlled demo app and Grafana Loki/Grafana Cloud logs for repeatable testing.

## Current Project Status

Phase 1 is complete.

The project now has a controlled production-like demo environment for later RAG and incident automation testing. The demo order service runs locally, emits structured JSON logs, supports normal business flows, exposes controlled error injection endpoints, includes a background reconciliation job, and can generate continuous synthetic traffic through a Python script.

A lightweight React/Vite control UI is available for manual testing and log generation. Logs are written locally and shipped to Grafana Cloud Loki through Grafana Alloy. Log visibility has been verified in Grafana Cloud Explore.

This means the project now has a reliable test signal for Phase 2: repository ingestion, RAG evaluation, log retrieval, and AI-assisted root cause analysis.

## Current Planning State

The project is still in early planning. Some implementation choices are intentionally undecided, including:

- Whether log monitoring should be polling-based, streaming, alert-driven, or event-driven.
- Whether Grafana Cloud or self-hosted Loki should be used beyond the initial testing phase.
- Which queue or worker system should be used.
- Which ticketing platform should be integrated first.
- Whether external integrations should use direct APIs, OAuth, MCP-style connectors, or a simpler hardcoded development setup first.
- Which deployment target is best for the backend.
- Whether the incident-analysis agent should run inside the backend, in a managed agent runtime such as Amazon Bedrock AgentCore, or in a separate worker service.
- Whether generation should use a managed model API or a self-hosted open-source model served through vLLM.

This roadmap keeps those areas open while organizing the current execution plan into practical phases.

## Target System Shape

The system is expected to contain the following major pieces:

- Demo production-like application that emits realistic logs and controllable failures.
- Log aggregation service, initially Grafana Loki or Grafana Cloud.
- FastAPI backend for ingestion, retrieval, monitoring, incident generation, and integrations.
- RAG pipeline for repository understanding.
- Queue or background worker system for long-running ingestion and incident workflows.
- Agent runtime for incident analysis, either inside the backend initially or deployed separately later.
- Model serving layer, which may be a managed LLM API initially and could later include self-hosted open-source models through vLLM.
- LLM observability, initially planned with LangFuse.
- Slack integration for concise notifications.
- Ticketing integration for detailed incident records.
- Dashboard frontend, planned in Flutter.
- Backend and frontend deployment flows.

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

Grafana Cloud Loki is the selected Phase 1 logging destination. Grafana Alloy is used locally to ship logs from `demo_order_service/backend/logs/demo-order-service.log` to Loki. The synthetic log generation approach is based on controlled failure injection through real application code paths, not merely fake log lines.

### Completed Outcome

Phase 1 produced a runnable local demo order service with normal API flows, structured JSON logging, controlled error injection endpoints, a background reconciliation job, a continuous traffic generator, a manual React/Vite control UI, and Grafana Alloy log shipping.

Logs from the local demo service have been verified in Grafana Cloud Loki through Grafana Explore. The project is now ready to move into Phase 2, where the repository knowledge base, RAG evaluation, log retrieval, and AI-assisted root cause analysis can be built against this stable test signal.

## Phase 2: FastAPI Backend, RAG Pipeline, And Log-Based Analysis

Create the core backend and validate the main intelligence loop through direct API calls before adding frontend or external notification systems.

### Goals

- Build a FastAPI backend.
- Add a repository ingestion API.
- Make ingestion asynchronous to avoid API timeout issues.
- Provide ingestion status updates while processing is running.
- Build the base RAG pipeline for Git repository knowledge.
- Add manual Q&A and log-analysis test endpoints.
- Add a formal RAG evaluation step with measurable quality metrics.
- Connect the backend to the test app logs in Grafana.
- Add a queue or background processing layer.
- Generate an incident analysis output containing:
  - Issue summary.
  - Root cause analysis.
  - Urgency or severity level.
  - Slack-ready short message.
  - Ticket-ready detailed message.
- Use LangFuse or similar observability to inspect LLM and RAG behavior.

### Repository Ingestion

The ingestion pipeline should prepare repository data for useful retrieval:

- Clone or access a GitHub repository.
- Parse relevant files.
- Chunk source code, configuration, package files, and documentation.
- Attach useful metadata, such as:
  - File path.
  - File type.
  - Package or module name, where available.
  - Repository and commit identifier.
  - Language or framework hints.
- Generate embeddings.
- Store indexed chunks in a vector database or equivalent retrieval store.

### Retrieval Optimization

The retrieval layer should be tested and improved iteratively. Possible techniques include:

- Query rewriting from raw log text into better repository-search queries.
- Hybrid search using both semantic similarity and keyword matching.
- Query routing to search the most relevant subset of repository data, such as source files, config files, dependency files, or documentation.
- Semantic caching for repeated logs and recurring errors.
- HyDE-style query expansion, if it proves useful.

These are not all required immediately, but the architecture should leave room for them.

### Post-Retrieval And Generation

The system should enrich retrieved context before generation where useful:

- Parent document or surrounding-code expansion.
- Sentence or code-window context.
- Related configuration or dependency context.
- Agentic re-querying when the first retrieval pass is insufficient.

The LLM should produce a structured incident analysis rather than a generic answer.

The model strategy is intentionally open. Early versions can use a managed LLM API for simplicity. Later versions may evaluate self-hosted open-source models through vLLM if cost, latency, privacy, or deployment control becomes important.

### RAG Evaluation

Add a dedicated evaluation step before relying on the RAG system for incident analysis.

The evaluation should use a small but explicit test dataset derived from the demo repository and known injected failures. It should include:

- Repository Q&A cases.
- Log-to-root-cause cases.
- Error-category classification cases.
- Retrieval cases where the expected source files are known.
- Negative cases where the system should say that evidence is insufficient.

Track critical RAG quality metrics such as:

- Retrieval precision.
- Retrieval recall.
- Hit rate for expected files or chunks.
- Mean reciprocal rank or similar ranking quality.
- Faithfulness or groundedness of the generated answer.
- Answer relevance.
- Context relevance.
- Root cause accuracy for known injected failures.
- Severity or urgency classification accuracy.

The goal is to measure whether the system is actually retrieving the right repository context and producing grounded analysis, rather than only producing plausible-looking incident summaries.

### Repository Updates

The backend should eventually handle new Git commits and refresh the knowledge base:

- Detect or accept a new commit.
- Update indexed repository knowledge.
- Remove or invalidate stale chunks.
- Verify that new repository information can be answered.
- Verify that deleted or changed information is no longer incorrectly used.

### Log Connection

The backend should connect to the Grafana/Loki log source after ingestion is complete.

The exact mechanism is still open:

- Periodic polling through Loki query APIs.
- Alert-driven ingestion from Grafana-managed alerts.
- Streaming or push-based ingestion, if available and practical.

For early testing, polling is likely sufficient and easier to reason about.

### Expected Outcome

All testing in this phase is backend-only and local. The backend can ingest a repository, query repository knowledge, read test logs, analyze detected errors, and return structured incident output through API calls.

## Phase 3: External App Integrations

Add outbound integrations after the backend incident-analysis flow works locally.

### Goals

- Add connection/configuration endpoints for Slack.
- Add connection/configuration endpoints for one ticketing platform.
- Implement a development-friendly auth strategy first.
- Send concise incident notifications to Slack.
- Create detailed tickets with logs, trace information, root cause analysis, and urgency.
- Store external message and ticket links so the dashboard can display them later.

### Auth And Integration Notes

For the first implementation, credentials may be manually configured or hardcoded for a single development user/environment.

Later, this should move toward proper OAuth or platform-specific app installation flows. MCP-style connectors may be considered, but direct platform APIs may be simpler for the first working version.

### Expected Outcome

When the backend detects and analyzes an issue, it can send a Slack message and create a ticket without frontend involvement.

## Phase 4: Flutter Frontend And Dashboard

Wrap the backend with a Flutter frontend that supports setup, monitoring, and operational review.

### Goals

- Build UI for connecting or selecting a GitHub repository.
- Trigger backend ingestion from the UI.
- Show asynchronous ingestion status until completion.
- Build UI for connecting the log service.
- Verify initial connectivity to Grafana/Loki.
- Build UI for connecting Slack.
- Build UI for connecting the ticketing platform.
- Enable listening mode only after required setup is complete:
  - Repository ingestion completed.
  - Log service connected.
  - Slack connected.
  - Ticketing platform connected.
- Show a dashboard with incident and workflow metrics.
- Test the app using Android Studio.

### Dashboard Scope

The dashboard should surface:

- Newly detected issues.
- Extracted error logs.
- Associated root cause analysis.
- Urgency or severity level.
- Count of detected issues.
- Count of Slack messages sent.
- Count of tickets created.
- Links to Slack messages.
- Links to ticketing platform records.
- Other useful operational metrics as the backend model becomes clearer.

### Expected Outcome

The full local workflow can be driven from the UI: connect services, ingest a repo, start listening, detect logs, generate analysis, send Slack messages, create tickets, and display status on the dashboard.

## Phase 5: Backend Deployment

Deploy the backend so the frontend and integrations can operate against a non-local service.

### Goals

- Choose an initial backend hosting approach.
- Deploy FastAPI backend and required workers.
- Decide whether the incident-analysis agent remains part of the backend/worker deployment or moves to a dedicated agent runtime.
- Evaluate Amazon Bedrock AgentCore as a possible managed runtime for deploying and operating the agent securely at scale.
- Evaluate vLLM as a possible serving layer for self-hosted open-source models, if managed model APIs are not the desired long-term path.
- Configure environment variables and secrets.
- Ensure access to the vector store, queue, observability, and external integrations.
- Verify log ingestion from Grafana/Loki still works after deployment.

### Open Deployment Options

Possible backend deployment targets include:

- AWS Lambda, if the architecture can fit serverless constraints.
- AWS App Runner or a container-based service.
- EC2 or a simpler VM-style deployment.
- Another managed container platform.
- Amazon Bedrock AgentCore for deploying and operating the incident-analysis agent separately from the core API/backend, if the agentic workflow becomes substantial enough to justify a managed agent runtime.
- vLLM on a GPU-backed VM or container platform for serving a self-hosted open-source model, if local model control, cost profile, or privacy requirements justify the operational complexity.

The choice should depend on background worker needs, long-running log monitoring behavior, queue choice, model-serving strategy, agent-runtime strategy, expected traffic, cost, and operational simplicity.

## Phase 6: Frontend Testing Against Deployed Backend

Point the Flutter frontend to the deployed backend and verify that behavior remains consistent.

### Goals

- Configure the frontend to use the deployed backend URL.
- Repeat repository ingestion testing.
- Repeat log service connection testing.
- Repeat Slack and ticketing integration testing.
- Confirm listening mode works with the deployed backend.
- Confirm dashboard metrics and links remain accurate.

### Expected Outcome

The system behaves the same with the deployed backend as it did during local backend testing.

## Phase 7: Frontend Deployment And Phone Testing

Package and test the Flutter frontend as a mobile app.

### Goals

- Build the Flutter app as an APK.
- Install and test the APK on a phone.
- Verify setup flows from the device.
- Verify dashboard behavior from the device.
- Verify Slack and ticket links open correctly.
- Confirm incident detection and automation still work end-to-end.

### Expected Outcome

The system can be used from a phone against the deployed backend while the demo test app continues to run locally and emit logs to the cloud log endpoint.

## End-To-End Validation Path

The intended validation path across phases is:

1. Run the local demo app.
2. Generate known error logs through injection endpoints.
3. Confirm logs appear in Grafana/Loki.
4. Ingest the demo repository into the RAG backend.
5. Manually test repository Q&A.
6. Evaluate RAG retrieval and generation quality with defined metrics.
7. Manually test log-to-analysis retrieval.
8. Connect backend log monitoring to Grafana/Loki.
9. Add queue-backed incident processing.
10. Generate structured incident output.
11. Observe RAG and LLM traces in LangFuse.
12. Send Slack notification.
13. Create ticket.
14. Display incident, Slack link, ticket link, and metrics in the dashboard.
15. Deploy backend.
16. Test frontend against deployed backend.
17. Build and test mobile APK.

## Important Working Assumptions

- The demo test app runs locally throughout the project.
- Logs from the local test app are pushed to a cloud-accessible logging endpoint.
- Grafana Cloud is the preferred first logging setup because it reduces infrastructure work.
- Backend functionality should be proven through direct API calls before frontend work begins.
- External integrations should be proven from the backend before being connected to the UI.
- The first version can use development-only credentials or manual configuration where necessary.
- Production-grade OAuth, multi-tenant configuration, and generalization to arbitrary repositories/log sources can be introduced after the core loop works.

## Current Definition Of Success

The project reaches its first complete milestone when:

- A local demo app emits realistic error logs.
- Those logs are visible through Grafana/Loki.
- The backend has ingested the related GitHub repository.
- The backend detects an error log.
- The agent uses repository context to generate a plausible issue summary, root cause analysis, and urgency level.
- A short message is sent to Slack.
- A detailed ticket is created.
- The dashboard shows the issue, analysis, counts, and external links.
- The same behavior works after backend deployment and from the Flutter mobile app.
