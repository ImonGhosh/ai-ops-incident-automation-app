# Phase 3: Local Repository Sync And Workspace Management

## Objective

Build the local repository sync and workspace layer for the AI-Ops backend.

Phase 1 created a controlled demo application that emits production-like logs. Phase 2 created the local FastAPI backend control plane, SQLite persistence, runtime directories, GitHub connection records, job records, and a repository sync endpoint that currently only queues work.

Phase 3 makes repository sync real.

The backend should be able to take a configured GitHub repository connection, clone or fetch the repository into `ai-ops-incident-automation-app/backend/runtime/repos`, record sync metadata, expose the latest synced snapshot, and provide safe read-only code navigation utilities that later phases can give to the local agent runtime.

This phase does not implement Loki querying, incident detection, agent analysis, Slack delivery, ticket creation, Flutter UI, AWS deployment, EFS, S3, or AWS AgentCore. Those are later phases.

## Why This Phase Exists

The final incident-analysis workflow depends on the agent being able to inspect the code that produced an error. Before logs and agents are connected, the backend needs a reliable local repository workspace contract.

Phase 3 establishes that contract locally:

- Repository connections become usable, not just stored.
- Repository sync jobs produce a real filesystem artifact.
- Each sync can be tied to a commit SHA.
- Later incident analysis can reference a stable repository snapshot.
- Agent tools can safely list, read, and search code without direct unrestricted filesystem access.

This local workspace is the development equivalent of the future cloud-mounted repository workspace used by AWS AgentCore.

## Target Local Architecture

```text
API client / future Flutter app
  |
  v
FastAPI backend running with uvicorn
  |
  |-- SQLite database
  |     |-- repository connection records
  |     |-- repository sync metadata
  |     |-- repository sync jobs
  |
  |-- SQS queue contract
  |     |-- repo.sync.requested
  |
  |-- local repository workspace
        |-- runtime/repos/{repo_id}
              |-- snapshots/{commit_sha}
              |-- current
              |-- work
```

The existing Phase 2 endpoint `POST /api/v1/repos/{repo_id}/sync` should remain the public API entry point for requesting sync. Phase 3 should add the implementation that processes the sync job locally.

## Final Production Direction

The Phase 3 implementation should preserve the same logical contract that will later be used in AWS:

```text
Local development:
  ai-ops-incident-automation-app/backend/runtime/repos/{repo_id}/snapshots/{commit_sha}

Future AWS runtime:
  /mnt/repos/{repo_id}/snapshots/{commit_sha}
```

The rest of the backend should not need to know whether the snapshot lives on local disk, EFS, S3 Files, or another mounted workspace. Code that needs repository context should receive a repository snapshot reference and use safe workspace utilities.

## Scope

### In Scope

- Clone a configured GitHub repository into a local workspace.
- Fetch updates for a repository that was already synced.
- Resolve and store the synced branch and commit SHA.
- Maintain a commit-addressed snapshot directory.
- Maintain a `current` reference to the latest successful snapshot.
- Store repository sync metadata in SQLite.
- Update sync job status from queued/running/completed/failed.
- Add safe repository inspection utilities:
  - list files
  - read file
  - search text
  - inspect common package/config files
- Add path traversal protection for all workspace reads.
- Add tests for clone/fetch behavior, metadata persistence, path safety, and inspection utilities.
- Document local usage.

### Out Of Scope

- Querying Loki.
- Creating incidents from logs.
- Running a local or cloud agent.
- Creating Slack messages or tickets.
- Building Flutter UI.
- AWS deployment.
- GitHub App installation flow.
- OAuth.
- Repository semantic indexing or vector search.
- Automated remediation or pull request generation.

## Repository Source Assumptions

Use the existing `repository_connections` table as the source of repository configuration.

Current fields:

- `id`
- `name`
- `provider`
- `owner`
- `repo`
- `default_branch`
- `connection_status`
- `last_sync_job_id`

For Phase 3, the first implementation can support public GitHub repositories over HTTPS using:

```text
https://github.com/{owner}/{repo}.git
```

Private repository support can be added through environment-based credentials if needed, but secrets must not be stored in code or committed files. If a token is added locally, it should come from `.env`, for example:

```text
GITHUB_TOKEN=...
```

The sync service should be designed so authentication can later move to GitHub App credentials or a managed secret store without changing route handlers.

## Local Filesystem Contract

Repository workspaces should live under the configured backend runtime root:

```text
runtime/
  repos/
    {repo_id}/
      work/
      snapshots/
        {commit_sha}/
      current
  incidents/
    {incident_id}/
      logs.json
      analysis.json
      evidence.json
  tmp/
```

### Directory Roles

- `runtime/repos/{repo_id}/work`
  - Internal mutable Git working copy used for clone/fetch/checkout operations.
  - Not exposed to agent tools.

- `runtime/repos/{repo_id}/snapshots/{commit_sha}`
  - Read-only or treated-as-immutable repository snapshot for a specific commit.
  - This is what later incident analysis should use.

- `runtime/repos/{repo_id}/current`
  - Reference to the latest successfully synced snapshot.
  - On platforms where symlinks are awkward, this can be represented by a small metadata file instead of a filesystem symlink.

- `runtime/incidents/{incident_id}`
  - Incident artifacts remain separate from repository snapshots.
  - Phase 3 should not write analysis files here except if tests need fixture data.

## Snapshot Strategy

The preferred model is immutable snapshots by commit SHA.

Expected sync behavior:

1. Locate the repository workspace for `repo_id`.
2. Clone the repository into `work` if it does not exist.
3. Fetch updates if `work` already exists.
4. Checkout the requested branch or default branch.
5. Resolve the current commit SHA.
6. Create `snapshots/{commit_sha}` if it does not already exist.
7. Copy or export repository contents into that snapshot.
8. Exclude `.git` from snapshots.
9. Update the repository metadata and `current` reference only after the snapshot is complete.
10. Mark the job completed.

If the sync fails, the previous successful `current` snapshot should remain valid.

## Database Changes

Phase 3 should persist enough metadata for later incident analysis to locate the correct repository snapshot.

Recommended additions to `repository_connections`:

- `clone_url`
- `sync_status`
- `last_synced_at`
- `last_synced_branch`
- `last_synced_commit_sha`
- `last_synced_local_path`
- `last_sync_error`

If keeping the connection table minimal is preferred, create a separate `repository_snapshots` or `repository_syncs` table instead.

Recommended separate snapshot table:

- `id`
- `repository_connection_id`
- `branch`
- `commit_sha`
- `local_path`
- `status`
- `created_at`
- `completed_at`
- `error_message`
- `job_id`

Either approach is acceptable for Phase 3 as long as:

- The latest successful snapshot can be found from a repository connection.
- A specific snapshot can be referenced by commit SHA.
- Failed sync attempts do not overwrite the latest successful snapshot metadata.
- Tests cover the chosen persistence behavior.

## Job Processing

Phase 2 creates `repo_sync` jobs and sends `repo.sync.requested` messages. Phase 3 should add a local way to process those jobs.

Acceptable local options:

- Add a small worker entry point that receives/polls queue messages and dispatches `repo_sync` jobs.
- Add a development-only command/script to process a specific sync job by ID.
- Add a service function that tests and local tools can call directly, while preserving the queue message contract.

The public API should still treat sync as asynchronous. Clone/fetch should not happen inside the normal request/response path for `POST /api/v1/repos/{repo_id}/sync`.

The service should update job status:

- `queued` when requested.
- `running` when processing starts.
- `completed` after metadata and snapshot are written.
- `failed` with an error message if Git operations or filesystem writes fail.

## Safe Repository Inspection

Phase 3 should add a repository workspace service with read-only utilities for later agent use.

Required utilities:

- `list_files(repo_id, commit_sha=None, path=None)`
  - Lists files under a snapshot.
  - Defaults to the latest successful snapshot when `commit_sha` is not provided.

- `read_file(repo_id, file_path, commit_sha=None)`
  - Reads a text file from a snapshot.
  - Enforces size limits.
  - Rejects binary or unsupported files where practical.

- `search_text(repo_id, query, commit_sha=None, include_globs=None, exclude_globs=None)`
  - Searches text files in a snapshot.
  - Should return path, line number, and matching line or excerpt.
  - Should enforce result limits.

- `inspect_repository(repo_id, commit_sha=None)`
  - Returns basic repository facts from common files when present, such as:
    - `pyproject.toml`
    - `requirements.txt`
    - `package.json`
    - `Dockerfile`
    - `docker-compose.yml`
    - `.github/workflows/*`
    - `README.md`

These utilities can start as internal Python services. Public HTTP endpoints are optional in Phase 3 unless they help local testing.

## Guardrails

All repository inspection must be restricted to the selected snapshot directory.

Required guardrails:

- Resolve paths before reading.
- Reject absolute paths from callers.
- Reject `..` traversal outside the snapshot.
- Reject symlink traversal outside the snapshot.
- Apply maximum file size limits for reads.
- Apply maximum search result limits.
- Avoid reading `.git`, secrets, local environment files, virtual environments, caches, and generated artifacts.
- Treat repository snapshots as read-only from the perspective of inspection tools.

Recommended default exclusions:

- `.git/`
- `.env`
- `.venv/`
- `venv/`
- `node_modules/`
- `__pycache__/`
- `.pytest_cache/`
- `dist/`
- `build/`
- `.mypy_cache/`
- `.ruff_cache/`
- `*.pyc`

## Suggested Backend Structure

Add or extend files under `backend/app` using the existing Phase 2 layout.

Suggested additions:

```text
backend/app/
  repositories/
    __init__.py
    git_client.py
    workspace.py
    inspection.py
  services/
    repository_sync_service.py
  workers/
    __init__.py
    repo_sync_worker.py
  schemas/
    repositories.py
  api/routes/
    repo_inspection.py
```

This is a suggestion, not a hard requirement. Keep the final structure consistent with the existing backend conventions:

- routes handle HTTP only
- services hold business logic
- database access stays isolated
- Git/filesystem operations stay behind small interfaces
- tests should not require live AWS credentials

## API Expectations

Existing endpoints should continue to work:

- `POST /api/v1/repos/{repo_id}/sync`
- `GET /api/v1/repos/{repo_id}/sync-jobs/{job_id}`
- `GET /api/v1/jobs/{job_id}`
- `GET /api/v1/connections/github/{connection_id}`

Optional Phase 3 inspection endpoints:

- `GET /api/v1/repos/{repo_id}/snapshots/current/files`
- `GET /api/v1/repos/{repo_id}/snapshots/{commit_sha}/files`
- `GET /api/v1/repos/{repo_id}/snapshots/current/files/{path}`
- `GET /api/v1/repos/{repo_id}/snapshots/{commit_sha}/files/{path}`
- `GET /api/v1/repos/{repo_id}/snapshots/current/search?q=...`
- `GET /api/v1/repos/{repo_id}/snapshots/{commit_sha}/search?q=...`
- `GET /api/v1/repos/{repo_id}/snapshots/current/inspect`
- `GET /api/v1/repos/{repo_id}/snapshots/{commit_sha}/inspect`

If these endpoints are added, they must use the same guardrails as the internal inspection utilities.

## Error Handling

Repository sync should fail clearly and safely.

Common failure cases to handle:

- repository connection does not exist
- unsupported provider
- repository not found
- authentication failure
- branch not found
- Git executable or library not available
- clone/fetch timeout
- invalid workspace path
- snapshot copy/export failure
- database commit failure

Failure behavior:

- mark the job as `failed`
- store a useful error message
- update repository sync status or snapshot status as failed
- preserve the previous successful snapshot
- return normal job status through existing job APIs

## Testing Requirements

Tests should be local and deterministic.

Recommended tests:

- Repository sync creates a queued job through the existing endpoint.
- Sync service marks a job `running` and then `completed`.
- Sync service creates `runtime/repos/{repo_id}/work`.
- Sync service creates `runtime/repos/{repo_id}/snapshots/{commit_sha}`.
- Snapshot excludes `.git`.
- Latest successful snapshot metadata is persisted.
- Re-sync at the same commit is idempotent.
- Failed sync marks the job failed and preserves previous current snapshot.
- Missing repository connection returns a clear error.
- Path traversal in `read_file` is rejected.
- Absolute paths in `read_file` are rejected.
- Symlink escape attempts are rejected where supported.
- File size limits are enforced.
- `list_files` respects exclusions.
- `search_text` returns path and line numbers.
- `inspect_repository` detects package/config files.

Tests should avoid network dependency where possible. Use one or more of:

- a temporary local Git repository fixture
- a bare local Git remote fixture
- mocked Git client behavior
- direct service-level tests around workspace inspection

Live GitHub sync can be documented as a manual smoke test, not required for the normal automated test suite.

## Documentation Requirements

Update backend documentation after implementation.

Documentation should include:

- how to request a repo sync
- how to process the local sync job
- expected runtime directory layout
- how to inspect latest synced files
- how to run tests
- limitations around private repositories
- any required local dependencies such as `git`

## Clear Task List

### 1. Review Existing Backend Contracts

- Confirm current GitHub connection schema and database model.
- Confirm current repo sync endpoint behavior.
- Confirm current job status helpers.
- Confirm runtime path helper behavior.
- Decide whether Phase 3 metadata belongs on `repository_connections` or a separate snapshot table.

### 2. Add Repository Sync Metadata

- Add fields or a new model for repository sync/snapshot metadata.
- Update schemas if API responses should expose sync metadata.
- Ensure SQLite initialization creates the new schema.
- Add tests for metadata persistence.

### 3. Build Local Workspace Path Helpers

- Add helpers for:
  - repository root path
  - mutable worktree path
  - snapshots root path
  - specific commit snapshot path
  - current snapshot reference
- Ensure directories are created only under `runtime/repos`.
- Add path resolution tests.

### 4. Implement Git Sync Client

- Build a small Git abstraction for clone/fetch/checkout/commit resolution.
- Support public GitHub HTTPS clone URL from owner/repo.
- Support branch selection from `default_branch`.
- Exclude `.git` from snapshots.
- Keep Git-specific behavior out of route handlers.

### 5. Implement Repository Sync Service

- Accept a job ID and repository connection ID.
- Mark the job running.
- Clone or fetch the repository.
- Resolve branch and commit SHA.
- Create or reuse the commit snapshot.
- Update latest successful sync metadata.
- Update the `current` reference.
- Mark the job completed.
- Mark the job failed on errors without corrupting previous metadata.

### 6. Add Local Job Processing Entry Point

- Add a local worker or command to process `repo.sync.requested` messages/jobs.
- Keep API sync requests asynchronous.
- Ensure tests can call the service directly without requiring live SQS.
- Document how to run the processor locally.

### 7. Build Repository Inspection Utilities

- Implement `list_files`.
- Implement `read_file`.
- Implement `search_text`.
- Implement `inspect_repository`.
- Add default exclusions and limits.
- Return structured results suitable for later agent use.

### 8. Add Workspace Guardrails

- Reject absolute paths.
- Reject path traversal outside snapshots.
- Reject unsafe symlink traversal.
- Enforce read size limits.
- Enforce search result limits.
- Avoid known cache, dependency, secret, and generated directories.
- Add focused tests for each guardrail.

### 9. Add Optional Inspection APIs

- Add read-only HTTP endpoints only if useful for local validation.
- Reuse internal inspection utilities.
- Return clear 404/400 errors for missing snapshots or unsafe paths.
- Add endpoint tests if implemented.

### 10. Update Documentation

- Update `backend/README.md`.
- Include local sync command or worker usage.
- Include runtime layout.
- Include manual smoke test steps.
- Include limitations and next-phase notes.

### 11. Verify

- Run backend tests.
- Add Phase 3 tests.
- Perform a manual sync against a local fixture or public GitHub repository.
- Confirm runtime layout matches the contract.
- Confirm previous Phase 2 tests still pass.

## Acceptance Criteria

Phase 3 is complete when:

- A configured GitHub repository can be synced locally.
- The sync job status moves through running to completed, or failed with a clear error.
- The synced commit SHA is recorded.
- A commit-based snapshot exists under `runtime/repos/{repo_id}/snapshots/{commit_sha}`.
- The latest successful snapshot can be resolved as the current snapshot.
- Failed syncs do not delete or corrupt the previous successful snapshot.
- Repository inspection utilities can safely list, read, search, and inspect code files.
- Path traversal and unsafe workspace access are blocked by tests.
- Automated tests pass without requiring live AWS credentials.
- Backend documentation explains how to run and validate local repository sync.

## Expected Outcome

At the end of Phase 3, the backend can sync the demo repository or another configured GitHub repository into a local workspace and expose safe code-navigation utilities.

This prepares Phase 4 to attach real log evidence to incidents and Phase 5 to run local agent analysis against stable repository snapshots.
