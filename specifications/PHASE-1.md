# Phase 1: Demo App And Production-Like Logging

## Objective

Build a controlled demo backend application that behaves like a small production service, emits structured logs, exposes intentional error injection endpoints, and sends logs to Grafana Cloud Loki.

This phase creates the foundation for later RAG, incident detection, and root cause analysis testing. The demo app should be simple enough to understand quickly, but realistic enough to produce meaningful logs across several failure categories.

A small React/Vite frontend will also be created for manual testing convenience. The UI is not the primary testing mechanism; proper repeatable log generation will still be done through Python scripts and direct API calls.

## Final Decision

The Phase 1 demo app will be a **FastAPI order service**.

The service will simulate a small e-commerce/order-processing backend with:

- Users.
- Products.
- Inventory.
- Orders.
- Simulated payments.
- Background reconciliation.
- Health and readiness endpoints.
- Structured JSON logging.
- Error injection endpoints for controlled incident generation.
- Automated traffic generation for normal and failure scenarios.
- A simple React/Vite UI for manually triggering normal and failure flows.

The app will run locally. Logs will be shipped to Grafana Cloud Loki so later phases can treat the log source as a remotely accessible production-like endpoint.

## Target Architecture

```text
Local Machine
  |
  |-- FastAPI demo order service
  |     |
  |     |-- SQLite database
  |     |-- Fake payment client
  |     |-- Background reconciliation job
  |     |-- Structured JSON logs
  |
  |-- React/Vite demo control UI
  |
  |-- Traffic/error generator script
  |
  |-- Log shipper
        |
        v
Grafana Cloud Loki
```

## Technology Choices

Use these choices for Phase 1:

- Backend framework: **FastAPI**
- Language: **Python**
- Local database: **SQLite**
- ORM/data layer: **SQLAlchemy**
- Validation: **Pydantic**
- Logging format: **structured JSON logs**
- Log destination: **Grafana Cloud Loki**
- Log shipping approach: **Promtail or Grafana Alloy**
- Manual test UI: **React + Vite**
- Local execution: **Docker Compose preferred where useful, but the app itself should also be runnable directly**
- Traffic generation: **Python script using HTTP requests**

SQLite is sufficient for Phase 1. Postgres can be introduced later if database realism becomes more important.

The React/Vite UI should stay intentionally simple. It exists to make local exploration easier, not to become the main product frontend. The main product frontend is still planned separately in Flutter during Phase 4.

## Demo App Domain

The app will model a basic order lifecycle:

1. A user exists.
2. Products exist with inventory counts.
3. A user places an order.
4. Inventory is reserved or reduced.
5. A fake payment is attempted.
6. The order is marked as created, paid, failed, or pending.
7. A background job periodically reconciles incomplete orders.

The domain should remain intentionally small. The purpose is not to build a full e-commerce system, but to create a realistic codebase and realistic operational failure modes.

## Required Functional Endpoints

Implement these normal application endpoints:

- `GET /health`
- `GET /ready`
- `POST /users`
- `GET /users/{user_id}`
- `GET /products`
- `POST /products`
- `POST /orders`
- `GET /orders/{order_id}`
- `GET /orders`
- `POST /payments/simulate`

The normal endpoints should emit useful `INFO` logs for successful requests and expected business events.

## Required Error Injection Endpoints

Implement a separate group of test-only endpoints under `/test/errors`.

Required endpoints:

- `POST /test/errors/runtime-exception`
- `POST /test/errors/db-connection`
- `POST /test/errors/db-slow-query`
- `POST /test/errors/validation`
- `POST /test/errors/inventory-mismatch`
- `POST /test/errors/payment-timeout`
- `POST /test/errors/payment-declined`
- `POST /test/errors/config-missing`
- `POST /test/errors/background-job-failure`

Each endpoint must intentionally produce a predictable failure and log it with a clear error category.

## Error Categories

Use the following canonical error categories:

| Category | Purpose |
| --- | --- |
| `runtime_exception` | Unexpected code exception |
| `database_connection_failure` | Database unavailable or simulated unavailable |
| `database_slow_query` | Slow query or timeout-like behavior |
| `validation_error` | Invalid request or malformed payload |
| `inventory_mismatch` | Business logic/data consistency issue |
| `payment_timeout` | External dependency timeout |
| `payment_declined` | External dependency returns failure |
| `configuration_error` | Required config missing or invalid |
| `background_job_failure` | Scheduled/background task failure |

These categories should appear consistently in logs so the later incident automation system can detect and classify them.

## Logging Requirements

All logs should be structured JSON.

Every application log should include:

- `timestamp`
- `level`
- `service`
- `environment`
- `message`
- `request_id`, when available
- `trace_id`, when available
- `endpoint`, when available
- `method`, when available
- `status_code`, when available

Error logs should additionally include:

- `error_category`
- `error_type`
- `error_message`
- `stack_trace`, where applicable
- `user_id`, where applicable
- `order_id`, where applicable
- `product_id`, where applicable
- `dependency`, where applicable
- `duration_ms`, where applicable

The logging design should make it possible for a downstream agent to inspect one log event or a short trace and infer what likely happened.

## Trace And Request Correlation

Add middleware that assigns or propagates:

- `request_id`
- `trace_id`

If incoming headers contain request or trace identifiers, reuse them. Otherwise generate new identifiers.

These IDs should be included in:

- Request start logs.
- Request completion logs.
- Error logs.
- Service-layer logs where practical.

## Database Requirements

Use SQLite for Phase 1.

Required tables:

- `users`
- `products`
- `orders`
- `order_items`, if needed

The database layer should be real enough for RAG to inspect:

- Models should be defined clearly.
- Repository or service functions should separate business logic from route handlers.
- Some errors should originate from the database/service layer rather than directly from route handlers.

## Fake Payment Dependency

Create a fake payment client module.

It should support:

- Successful payment.
- Payment timeout.
- Payment declined.
- Unexpected dependency error, optional.

The order creation path should call this fake payment client so payment-related failures have realistic call paths and stack traces.

## Background Job

Add one lightweight background process or scheduled task.

Recommended job:

- Periodically scan for pending orders.
- Attempt to reconcile or mark stale orders.
- Emit logs for normal reconciliation.
- Support a controlled failure mode through `/test/errors/background-job-failure`.

This gives the system non-request-based logs, which are useful for production-like testing.

## Traffic And Error Generation

Create a script that continuously produces logs.

The script should:

- Call normal endpoints most of the time.
- Call error injection endpoints at configurable intervals.
- Randomize user/product/order inputs enough to avoid identical logs every time.
- Allow a run duration or infinite mode.
- Print a short local summary of generated requests.

Recommended script name:

- `scripts/generate_traffic.py`

Current repository location:

- `demo_order_service/scripts/generate_traffic.py`

Configuration should allow:

- Base URL.
- Requests per minute.
- Error rate.
- Error category selection.
- Run duration.

The script and direct API calls remain the source of truth for repeatable testing. The UI is useful for visual/manual exploration, but automated validation should not depend on UI clicks.

## Demo Control UI

Create a small React/Vite frontend for manually exercising the demo app.

The UI should provide:

- Basic service status display using `/health` and `/ready`.
- Buttons or forms for common normal flows:
  - Create user.
  - List products.
  - Create product.
  - Create order.
  - List orders.
- Buttons for each error injection endpoint.
- A simple response panel showing the latest API response.
- A small recent-actions panel showing what was triggered from the UI.

The UI does not need authentication, advanced state management, routing, charts, or a polished production design. It should be a practical local control panel for triggering behavior and then checking the corresponding logs in Grafana.

The UI should make it obvious which action was triggered and which error category is expected, but it should not replace the structured logs or the traffic generator as the basis for later testing.

## Grafana Cloud Loki Integration

Use Grafana Cloud Loki as the Phase 1 log destination.

Required setup:

- Create or use an existing Grafana Cloud stack.
- Configure Loki credentials.
- Configure Promtail or Grafana Alloy locally.
- Ship the demo app logs to Grafana Cloud Loki.
- Add labels that make logs easy to query.

Recommended Loki labels:

- `service="demo-order-service"`
- `environment="local"`
- `app="ai-ops-demo"`
- `level`

Avoid putting high-cardinality values like `request_id`, `trace_id`, `user_id`, or `order_id` into Loki labels. Keep those inside the JSON log body.

## Log Verification Requirements

Phase 1 is complete only after these checks pass:

- The app starts locally.
- Health and readiness endpoints work.
- Normal API calls produce `INFO` logs.
- Each error injection endpoint produces an `ERROR` log.
- Error logs contain the correct `error_category`.
- Stack traces are present for exception-based failures.
- Request and trace IDs are present.
- Logs are visible in Grafana Cloud Loki.
- Logs can be queried by service, environment, level, and error category.
- The traffic generator can produce a continuous mix of normal and error logs.

## Suggested Implementation Tasks

### Task 1: Create Project Structure

Create the initial backend structure for the demo service.

Expected areas:

- App entrypoint.
- API routers.
- Database models.
- Database session setup.
- Service layer.
- Fake payment client.
- Logging configuration.
- Background job module.
- React/Vite frontend.
- Scripts folder.
- Configuration module.

### Task 2: Implement Core FastAPI App

Implement:

- App startup.
- Health endpoint.
- Readiness endpoint.
- Request ID and trace ID middleware.
- Basic structured logging.
- Global exception handling.

### Task 3: Implement Database Layer

Implement:

- SQLite connection.
- SQLAlchemy models.
- Database initialization.
- Basic seed data for products.
- Data access functions.

### Task 4: Implement Business Endpoints

Implement:

- User creation and lookup.
- Product creation and listing.
- Order creation.
- Order lookup and listing.
- Simulated payment endpoint.

Normal app flows should create enough logs to represent healthy production behavior.

### Task 5: Implement Fake Payment Client

Implement payment outcomes:

- Success.
- Timeout.
- Decline.
- Optional unexpected error.

Use this client from the order flow.

### Task 6: Implement Error Injection Endpoints

Implement all required `/test/errors/*` endpoints.

Each endpoint should:

- Trigger one clear failure mode.
- Log with the correct canonical error category.
- Return a predictable response to the caller.

### Task 7: Implement Background Job

Implement a simple reconciliation job that logs periodic activity and supports an intentional failure mode.

### Task 8: Implement Traffic Generator

Create a script that calls normal and error endpoints repeatedly.

The script should be configurable and usable for local testing without manual endpoint calls.

### Task 9: Implement Demo Control UI

Create a simple React/Vite UI that calls the FastAPI backend.

The UI should support:

- Checking health and readiness.
- Triggering normal business flows.
- Triggering each error injection endpoint.
- Showing the latest API response.
- Showing recent manually triggered actions.

Keep the UI lightweight. It is a manual testing aid for Phase 1, not the final dashboard.

### Task 10: Configure Loki Log Shipping

Add local log shipping configuration for Grafana Cloud Loki.

This should include:

- Required environment variables.
- Promtail or Grafana Alloy config.
- Instructions for running the log shipper.
- Log labels.

### Task 11: Verify Logs In Grafana

Manually verify:

- Logs arrive in Grafana Cloud Loki.
- Normal logs can be queried.
- Error logs can be queried.
- Each error category appears.
- Logs contain enough structured context for later RAG analysis.
- UI-triggered actions create the expected backend logs.
- Script-triggered actions create the expected backend logs.

### Task 12: Document Phase 1 Usage

Add or update usage documentation covering:

- How to run the demo app.
- How to run the React/Vite demo UI.
- How to initialize the database.
- How to run the traffic generator.
- How to configure Grafana Cloud Loki credentials.
- How to query logs in Grafana.
- How to verify each error category.

## Phase 1 Deliverables

Phase 1 should produce:

- A runnable FastAPI demo order service.
- SQLite-backed app data.
- Structured JSON logs.
- Request and trace correlation.
- Error injection endpoints.
- Background job logs.
- Traffic generation script.
- React/Vite demo control UI.
- Grafana Cloud Loki log shipping configuration.
- Documentation for local execution and log verification.

## Out Of Scope For Phase 1

Do not implement these in Phase 1:

- RAG ingestion.
- LLM-based root cause analysis.
- Slack integration.
- Ticketing integration.
- Flutter frontend.
- Product dashboard frontend.
- Production backend deployment.
- Full OAuth flows.
- Multi-repository support.
- Generalized arbitrary log source support.

Phase 1 should focus only on creating a reliable production-like test signal for the later automation system.

## Completion Criteria

Phase 1 is complete when a developer can:

1. Start the demo order service locally.
2. Generate normal traffic.
3. Trigger each defined error category.
4. Trigger normal and error flows from the React/Vite UI for manual exploration.
5. See structured logs locally.
6. See the same logs in Grafana Cloud Loki.
7. Query logs by service, environment, level, and error category.
8. Leave the traffic generator running to continuously produce production-like log activity.
