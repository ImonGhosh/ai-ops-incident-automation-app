# Phase 8.1: Automatic Repository Sync Trigger

## Overview

Phase 8.1 adds automatic repository sync triggering when a new commit is detected on the application's configured GitHub repository connection.

Phases 1-8 already provide the local incident automation workflow: repository connections, manual repository sync, immutable snapshots, Loki-backed incident detection, local agent analysis, delivery records, Slack/ticket delivery, and a Nuxt dashboard for local workflow testing.

The remaining gap before Phase 9 is repository freshness. In Phase 8, users can manually press `Re-sync`, but the system does not yet notice when the tracked repository branch receives a new commit. Phase 8.1 closes that gap with a focused local worker that watches the single active repository, compares the latest remote branch head with the latest stored snapshot, and queues the existing repository sync flow when the remote commit is newer or missing locally.

For now, the application supports one repository only. The implementation should use the current repository connection model, but product behavior, worker behavior, tests, and validation should assume there is one active configured repository. Multi-repository watching is deferred.

This phase must not create a second repository sync implementation. The watcher should only decide whether sync is needed, then reuse the existing queued `repo_sync` job model and the existing repository sync worker.

## Product Behavior

The intended behavior is:

1. User configures one GitHub repository connection.
2. User performs an initial sync, or the watcher queues one if no snapshot exists.
3. A new commit lands on the configured branch.
4. The repository commit watcher detects that the remote branch head differs from the latest completed snapshot.
5. The watcher queues a normal repository sync job.
6. The existing repo sync worker processes the queued job.
7. The latest repository snapshot and current reference update.
8. The dashboard reflects the new sync job and snapshot state through existing repository/job APIs.

Manual `Re-sync` remains available as a fallback and debug action.

## Local Runtime Model

Phase 8.1 adds one more terminal-driven local worker:

```text
Nuxt dashboard
  -> local FastAPI backend
      -> SQLite
      -> local queue mode job records
      -> local filesystem runtime storage
      -> terminal-run repository commit watcher
          -> checks the configured GitHub repository branch head
          -> queues repo_sync jobs when needed
      -> terminal-run repo sync worker
          -> performs clone/fetch/export snapshot work
      -> terminal-run Loki poll worker, when automated detection is desired
      -> terminal-run incident analysis worker
      -> terminal-run incident delivery worker
```

The dashboard should continue to treat repository sync as background automation. It should not start or stop worker processes.

## Implementation Approach

Add remote commit detection to the backend without changing the existing sync path.

Recommended shape:

- Add a `LocalGitClient` method for remote branch head lookup using `git ls-remote`.
- Add a repository commit watcher service that:
  - resolves the active GitHub repository connection,
  - reports a clear no-op result when no repository is configured,
  - resolves the repository's latest remote branch head,
  - loads the latest successful stored snapshot,
  - decides whether a sync is needed,
  - prevents duplicate queued/running sync jobs,
  - queues an existing `repo_sync` job when needed,
  - returns structured scan results for logging and tests.
- Add a terminal worker module that can run one scan or poll on an interval.
- Keep the service callable from future production triggers such as GitHub webhooks, scheduled Lambda, EventBridge, or another cloud worker.

## Duplicate Prevention

The watcher must avoid repeatedly queuing sync jobs while sync work is already pending.

Before creating a new `repo_sync` job, check for existing jobs where:

- `job_type = repo_sync`
- `resource_type = repository_connection`
- `resource_id = repository.id`
- `status` is `queued` or `running`

If a queued or running sync already exists for the repository, the watcher should no-op for that repository and report that an active sync job already exists.

If the implementation includes `detected_commit_sha` in the job payload, tests should also verify that repeated detections of the same remote SHA do not create duplicate jobs.

## Job And Status Information

Repository sync jobs should remain normal `repo_sync` jobs so existing APIs, workers, and dashboard screens continue to work.

The queued job payload may include extra metadata for diagnostics, for example:

```json
{
  "repository_connection_id": "repo-id",
  "trigger": "commit_watcher",
  "detected_commit_sha": "remote-commit-sha",
  "branch": "main"
}
```

The queue message should remain compatible with the existing `repo.sync.requested` contract.

The repository connection's `last_sync_job_id` should be updated when the watcher queues a sync job.

## Worker Controls

Add safe local CLI controls:

- `--once` to run one scan and exit.
- `--interval-seconds` to poll repeatedly.
- Optional `--repository-id` for focused testing, while normal mode still treats the app as single-repository.
- Graceful shutdown on `Ctrl+C`.

Suggested module name:

```text
app.workers.repository_commit_watcher
```

Suggested local commands:

```text
python -m app.workers.repository_commit_watcher --once
python -m app.workers.repository_commit_watcher --interval-seconds 60
python -m app.workers.repository_commit_watcher --repository-id <repo_id> --once
```

## Task List

1. Add a `LocalGitClient` remote branch head lookup method.
2. Validate branch names safely before passing them to Git commands.
3. Add repository commit watcher result models or dataclasses.
4. Add a service for resolving the active repository connection.
5. Add a service for scanning one repository connection.
6. Compare the remote branch head with the latest successful repository snapshot.
7. Treat missing snapshots as requiring sync.
8. Treat matching remote and local commit SHAs as no-op.
9. Check for existing queued/running repo sync jobs before queuing new work.
10. Add a helper that queues a repo sync job through the existing job and queue message contracts.
11. Update `RepositoryConnection.last_sync_job_id` when auto-sync is queued.
12. Include watcher metadata in the job payload for diagnostics without breaking existing workers.
13. Add the terminal-driven repository commit watcher worker.
14. Add CLI options for one-shot scans, polling interval, and optional repository ID override.
15. Add graceful shutdown behavior for polling mode.
16. Add concise worker logging or JSON output for local testing.
17. Update backend documentation with the local watcher command.
18. Update roadmap or checklist references only if needed after implementation.

## Tests

Add focused backend tests for:

1. Remote branch head lookup returns the expected commit SHA.
2. Invalid branch names are rejected safely.
3. No configured repository produces a clear no-op result.
4. A repository with no successful snapshot queues an initial sync.
5. A repository whose latest snapshot matches remote head no-ops.
6. A repository with a newer remote head queues a sync job.
7. Auto-created sync jobs use `JOB_TYPE_REPO_SYNC` and `RESOURCE_TYPE_REPOSITORY_CONNECTION`.
8. Auto-created sync jobs send the existing `repo.sync.requested` queue message.
9. `RepositoryConnection.last_sync_job_id` is updated when a job is queued.
10. Existing queued sync jobs prevent duplicate auto-sync creation.
11. Existing running sync jobs prevent duplicate auto-sync creation.
12. Remote lookup failure is reported clearly.
13. Worker one-shot mode calls the scan service and exits with an appropriate status.

## Local Validation Flow

Use this flow to validate Phase 8.1 end to end:

1. Start the FastAPI backend with local SQLite and `QUEUE_MODE=local`.
2. Create or inspect a GitHub repository connection.
3. Ensure the repository has an initial completed snapshot, or run the watcher once to queue initial sync.
4. Start or manually run the existing repo sync worker for queued sync jobs.
5. Push a new commit to the configured branch.
6. Run the repository commit watcher with `--once`, or run polling mode.
7. Verify a new `repo_sync` job is queued.
8. Run the repo sync worker for the queued job.
9. Verify a new completed repository snapshot exists for the new commit.
10. Verify the repository screen shows the updated sync state.

## Out Of Scope

These are intentionally deferred:

- GitHub webhook ingestion.
- GitHub App installation or OAuth flows.
- Clerk authentication and tenant/project scoping.
- Multi-repository watching or project-level repository selection.
- Cloud scheduled workers or Lambda deployment.
- Direct worker process control from the dashboard.
- Replacing the existing repository sync worker.
- Automatic remediation or PR creation.

## Expected Outcome

At the end of Phase 8.1, the configured repository stays current without requiring users to manually press `Re-sync` after every commit.

When a new commit appears on a tracked branch, the application detects it, queues a normal repository sync job, and the existing sync worker updates the latest repository snapshot. The implementation remains local and terminal-driven, but the service design stays compatible with future production triggers.
