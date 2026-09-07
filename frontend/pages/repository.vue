<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { JobResponse, RepoSyncJobResponse, SetupStatusResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'
type SyncTimelineStep = {
  label: string
  value: string
  timestamp: string
  tone: StatusTone
}

const backend = useBackendApi()
const setupState = useClientAsyncState<SetupStatusResponse>()
const syncState = useClientAsyncState<RepoSyncJobResponse>()
const jobDetailState = useClientAsyncState<JobResponse>()
const queuedSyncJob = ref<RepoSyncJobResponse | null>(null)

const setup = computed(() => setupState.data.value)
const repository = computed(() => setup.value?.repository ?? null)
const latestJob = computed(() => setup.value?.latest_repo_sync_job ?? null)
const latestSnapshot = computed(() => setup.value?.latest_repository_snapshot ?? null)
const selectedJobId = computed(
  () => queuedSyncJob.value?.job_id ?? latestJob.value?.id ?? repository.value?.last_sync_job_id ?? null
)
const jobDetail = computed(() => jobDetailState.data.value)
const repositoryUrl = computed(() =>
  repository.value
    ? `https://github.com/${encodeURIComponent(repository.value.owner)}/${encodeURIComponent(repository.value.repo)}`
    : null
)
const commitUrl = computed(() => {
  if (!repositoryUrl.value || !latestSnapshot.value?.commit_sha) {
    return null
  }
  return `${repositoryUrl.value}/commit/${encodeURIComponent(latestSnapshot.value.commit_sha)}`
})

const pageTone = computed<StatusTone>(() => {
  if (setupState.isError.value || syncState.isError.value) {
    return 'danger'
  }
  if (latestSnapshot.value?.status === 'completed') {
    return 'success'
  }
  return repository.value ? 'warning' : 'neutral'
})

const pageStatusLabel = computed(() => {
  if (setupState.isPending.value) {
    return 'Refreshing'
  }
  if (jobDetailState.isPending.value) {
    return 'Checking job'
  }
  if (syncState.isPending.value) {
    return 'Queueing sync'
  }
  if (!repository.value) {
    return 'No repository'
  }
  return latestSnapshot.value?.status === 'completed' ? 'Snapshot ready' : 'Sync needed'
})

const syncJobDisplay = computed(() => {
  if (jobDetail.value) {
    return {
      id: jobDetail.value.id,
      status: jobDetail.value.status
    }
  }
  if (queuedSyncJob.value) {
    return {
      id: queuedSyncJob.value.job_id,
      status: queuedSyncJob.value.status
    }
  }
  if (latestJob.value) {
    return {
      id: latestJob.value.id,
      status: latestJob.value.status
    }
  }
  return null
})

const isRepositorySyncActive = computed(() =>
  ['queued', 'running'].includes(syncJobDisplay.value?.status ?? '')
)

const canRequestSync = computed(
  () =>
    Boolean(repository.value?.id) &&
    !setupState.isPending.value &&
    !syncState.isPending.value &&
    !isRepositorySyncActive.value
)

const syncButtonLabel = computed(() => {
  const status = syncJobDisplay.value?.status

  if (syncState.isPending.value) {
    return 'Queueing sync'
  }
  if (!repository.value) {
    return 'Configure repository'
  }
  if (status === 'queued' || status === 'running') {
    return 'Syncing'
  }
  if (status === 'failed' || status === 'cancelled') {
    return 'Retry sync'
  }
  if (latestSnapshot.value?.status === 'completed') {
    return 'Sync latest changes'
  }
  return 'Sync repository'
})

const syncTimelineItems = computed<SyncTimelineStep[]>(() => {
  const status = syncJobDisplay.value?.status ?? 'idle'
  const hasJob = Boolean(syncJobDisplay.value)
  const isFailed = status === 'failed' || status === 'cancelled'
  const snapshotCreated = Boolean(latestSnapshot.value)
  const isComplete = status === 'completed' || latestSnapshot.value?.status === 'completed'

  return [
    {
      label: 'Queued',
      value: status === 'queued' ? 'Active' : hasJob ? 'Done' : 'Waiting',
      timestamp: formatDateTime(jobDetail.value?.created_at ?? latestJob.value?.created_at),
      tone: status === 'queued' ? 'warning' : hasJob ? 'success' : 'neutral'
    },
    {
      label: 'Running',
      value: status === 'running' ? 'Active' : jobDetail.value?.started_at ? 'Done' : 'Waiting',
      timestamp: formatDateTime(jobDetail.value?.started_at),
      tone: isFailed ? 'danger' : status === 'running' ? 'warning' : jobDetail.value?.started_at ? 'success' : 'neutral'
    },
    {
      label: 'Snapshot created',
      value: snapshotCreated ? shortCommit(latestSnapshot.value?.commit_sha) : 'Waiting',
      timestamp: formatDateTime(latestSnapshot.value?.created_at),
      tone: snapshotCreated ? statusTone(latestSnapshot.value?.status) : isFailed ? 'danger' : 'neutral'
    },
    {
      label: isFailed ? 'Failed' : 'Completed',
      value: isFailed ? 'Needs review' : isComplete ? 'Done' : 'Waiting',
      timestamp: formatDateTime(jobDetail.value?.completed_at ?? latestSnapshot.value?.completed_at),
      tone: isFailed ? 'danger' : isComplete ? 'success' : 'neutral'
    }
  ]
})

async function refreshRepository() {
  await setupState.execute(() => backend.getSetupStatus())
  await refreshSelectedJob()
}

async function requestSync() {
  const repoId = repository.value?.id
  if (!repoId || !canRequestSync.value) {
    return
  }

  const response = await syncState.execute(() => backend.requestRepoSync(repoId))
  if (!response) {
    return
  }

  queuedSyncJob.value = response
  await setupState.execute(() => backend.getSetupStatus())
  await refreshSelectedJob(response.job_id)
}

async function refreshSelectedJob(jobId = selectedJobId.value) {
  const repoId = repository.value?.id
  if (!jobId) {
    jobDetailState.reset()
    return
  }

  await jobDetailState.execute(() =>
    repoId ? backend.getRepoSyncJob(repoId, jobId) : backend.getJob(jobId)
  )
}

function statusTone(status?: string | null): StatusTone {
  if (!status) {
    return 'neutral'
  }
  if (status === 'completed') {
    return 'success'
  }
  if (status === 'failed' || status === 'cancelled') {
    return 'danger'
  }
  return 'warning'
}

function shortCommit(commitSha?: string | null): string {
  return commitSha ? commitSha.slice(0, 12) : 'No commit'
}

function formatStatus(value?: string | null): string {
  if (!value) {
    return 'None'
  }
  return value
    .split(/[-_\s]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function formatDateTime(value?: string | null): string {
  if (!value) {
    return 'Not available'
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  }).format(new Date(value))
}

onMounted(() => {
  void refreshRepository()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <h1>Repository & Snapshot Status</h1>
        <p class="page-intro">
          Track the configured code repository, latest sync job, and active code snapshot.
        </p>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
        <button
          class="button-secondary"
          type="button"
          :disabled="setupState.isPending.value"
          @click="refreshRepository"
        >
          Refresh
        </button>
        <button
          class="button-primary repository-sync-button"
          type="button"
          :disabled="!canRequestSync"
          @click="requestSync"
        >
          {{ syncButtonLabel }}
        </button>
      </div>
    </header>

    <div
      v-if="setupState.error.value || syncState.error.value || jobDetailState.error.value"
      class="alert-panel alert-panel--danger"
    >
      <strong>Repository request failed</strong>
      <span>
        {{
          jobDetailState.error.value?.message ??
          syncState.error.value?.message ??
          setupState.error.value?.message
        }}
      </span>
    </div>

    <div v-if="setupState.isPending.value && !setup" class="glass-panel">
      <div class="empty-state-row">Loading repository workflow state.</div>
    </div>

    <div class="dashboard-grid dashboard-grid--three">
      <article class="data-card repository-status-card">
        <p class="metric-label">Repository</p>
        <p class="metric-value repository-card-value">
          {{ repository ? `${repository.owner}/${repository.repo}` : 'Missing' }}
        </p>
        <p class="metric-note">
          {{
            repository
              ? `${formatStatus(repository.connection_status)} on ${repository.default_branch}`
              : 'Create a GitHub connection in Setup.'
          }}
        </p>
        <a
          v-if="repositoryUrl"
          class="repository-card-link"
          :href="repositoryUrl"
          target="_blank"
          rel="noreferrer"
        >
          <span>GitHub repository</span>
          <svg class="external-link-icon" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M6 3h7v7h-1.5V5.6l-6.4 6.4L4 10.9l6.4-6.4H6V3Z" />
            <path d="M3.5 4.5h3V6h-2v5.5H10v-2h1.5v3.5h-8V4.5Z" />
          </svg>
        </a>
      </article>
      <article class="data-card repository-status-card">
        <p class="metric-label">Latest sync</p>
        <p class="metric-value repository-card-value">
          {{ formatStatus(latestJob?.status ?? queuedSyncJob?.status) }}
        </p>
        <p class="metric-note">
          {{
            latestJob
              ? `Updated ${formatDateTime(latestJob.updated_at)}`
              : queuedSyncJob
                ? 'Sync request has been queued.'
                : 'No sync has been requested yet.'
          }}
        </p>
      </article>
      <article class="data-card repository-status-card">
        <p class="metric-label">Latest snapshot</p>
        <a
          v-if="commitUrl"
          class="metric-value repository-card-value repository-card-value--link"
          :href="commitUrl"
          target="_blank"
          rel="noreferrer"
        >
          <span>{{ shortCommit(latestSnapshot?.commit_sha) }}</span>
          <svg class="external-link-icon" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M6 3h7v7h-1.5V5.6l-6.4 6.4L4 10.9l6.4-6.4H6V3Z" />
            <path d="M3.5 4.5h3V6h-2v5.5H10v-2h1.5v3.5h-8V4.5Z" />
          </svg>
        </a>
        <p v-else class="metric-value repository-card-value">
          {{ shortCommit(latestSnapshot?.commit_sha) }}
        </p>
        <p class="metric-note">
          {{
            latestSnapshot
              ? `${latestSnapshot.branch ?? repository?.default_branch ?? 'Unknown branch'} - ${formatDateTime(latestSnapshot.completed_at)}`
              : repository
                ? 'Run sync to create the first snapshot.'
                : 'Configure a repository first.'
          }}
        </p>
      </article>
    </div>

    <div class="setup-grid">
      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Repository connection</h2>
          <AppStatusPill
            :label="repository?.connection_status ?? 'Not configured'"
            :tone="repository ? 'success' : 'warning'"
          />
        </div>
        <div v-if="!repository" class="empty-state-row state-empty-row">
          No repository connection is configured yet.
        </div>
        <div v-else class="readiness-list">
          <div class="readiness-row">
            <span class="state-dot" :class="repository ? 'state-dot--success' : 'state-dot--warning'" />
            <span>Provider</span>
            <strong>{{ repository?.provider ?? 'GitHub' }}</strong>
          </div>
          <div class="readiness-row">
            <span class="state-dot" :class="repository ? 'state-dot--success' : 'state-dot--warning'" />
            <span>Default branch</span>
            <strong>{{ repository?.default_branch ?? 'Not configured' }}</strong>
          </div>
          <div class="readiness-row">
            <span class="state-dot" :class="repository ? 'state-dot--success' : 'state-dot--warning'" />
            <span>Sync history</span>
            <strong>{{ repository?.last_sync_job_id ? 'Available' : 'No sync yet' }}</strong>
          </div>
          <div class="readiness-row">
            <span class="state-dot" :class="repository ? 'state-dot--success' : 'state-dot--warning'" />
            <span>Updated</span>
            <strong>{{ formatDateTime(repository?.updated_at) }}</strong>
          </div>
        </div>
      </article>

      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Latest snapshot</h2>
          <AppStatusPill
            :label="latestSnapshot?.status ?? 'Not available'"
            :tone="statusTone(latestSnapshot?.status)"
          />
        </div>
        <div v-if="!latestSnapshot" class="empty-state-row state-empty-row">
          No completed repository snapshot is available yet.
        </div>
        <div v-else class="readiness-list">
          <div class="readiness-row">
            <span class="state-dot" :class="`state-dot--${statusTone(latestSnapshot?.status)}`" />
            <span>Commit</span>
            <strong>{{ shortCommit(latestSnapshot?.commit_sha) }}</strong>
          </div>
          <div class="readiness-row">
            <span class="state-dot" :class="`state-dot--${statusTone(latestSnapshot?.status)}`" />
            <span>Branch</span>
            <strong>{{ latestSnapshot?.branch ?? repository?.default_branch ?? 'Unknown' }}</strong>
          </div>
          <div class="readiness-row">
            <span class="state-dot" :class="`state-dot--${statusTone(latestSnapshot?.status)}`" />
            <span>Completed</span>
            <strong>{{ formatDateTime(latestSnapshot?.completed_at) }}</strong>
          </div>
          <div class="readiness-row">
            <span class="state-dot" :class="latestSnapshot?.error_message ? 'state-dot--danger' : 'state-dot--success'" />
            <span>Error</span>
            <strong>{{ latestSnapshot?.error_message ?? 'None' }}</strong>
          </div>
        </div>
      </article>
    </div>

    <div class="glass-panel">
      <div class="section-heading">
        <h2>Sync progress</h2>
        <div class="section-actions">
          <AppStatusPill
            :label="syncJobDisplay?.status ?? 'Idle'"
            :tone="statusTone(syncJobDisplay?.status)"
          />
          <button
            class="button-secondary"
            type="button"
            :disabled="!selectedJobId || jobDetailState.isPending.value"
            @click="refreshSelectedJob()"
          >
            {{ jobDetailState.isPending.value ? 'Checking' : 'Refresh progress' }}
          </button>
        </div>
      </div>

      <div class="repository-sync-timeline" aria-label="Repository sync progress">
        <div
          v-for="item in syncTimelineItems"
          :key="item.label"
          class="repository-sync-step"
          :class="`repository-sync-step--${item.tone}`"
        >
          <span class="repository-sync-marker" />
          <strong>{{ item.label }}</strong>
          <span>{{ item.value }}</span>
          <small>{{ item.timestamp }}</small>
        </div>
      </div>

      <div class="repository-sync-summary">
        <div class="repository-sync-fact">
          <span>Current status</span>
          <strong>{{ formatStatus(syncJobDisplay?.status) }}</strong>
        </div>
        <div class="repository-sync-fact">
          <span>Latest snapshot</span>
          <strong>{{ latestSnapshot ? shortCommit(latestSnapshot.commit_sha) : 'Awaiting snapshot' }}</strong>
        </div>
        <div class="repository-sync-fact">
          <span>Latest update</span>
          <strong>{{ formatDateTime(jobDetail?.updated_at ?? latestJob?.updated_at ?? latestSnapshot?.updated_at) }}</strong>
        </div>
      </div>

      <div v-if="jobDetail?.error_message ?? latestJob?.error_message" class="inline-error sync-error">
        {{ jobDetail?.error_message ?? latestJob?.error_message }}
      </div>
    </div>
  </section>
</template>
