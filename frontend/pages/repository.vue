<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { JobResponse, RepoSyncJobResponse, SetupStatusResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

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

const canRequestSync = computed(
  () => Boolean(repository.value?.id) && !setupState.isPending.value && !syncState.isPending.value
)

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
      status: jobDetail.value.status,
      messageId: jobDetail.value.sqs_message_id ?? 'local queue'
    }
  }
  if (queuedSyncJob.value) {
    return {
      id: queuedSyncJob.value.job_id,
      status: queuedSyncJob.value.status,
      messageId: queuedSyncJob.value.sqs_message_id ?? 'local queue'
    }
  }
  if (latestJob.value) {
    return {
      id: latestJob.value.id,
      status: latestJob.value.status,
      messageId: latestJob.value.error_message ?? 'tracked by backend'
    }
  }
  return null
})

const jobLifecycleItems = computed(() => [
  {
    label: 'Created',
    value: formatDateTime(jobDetail.value?.created_at),
    tone: jobDetail.value?.created_at ? 'success' : 'neutral'
  },
  {
    label: 'Started',
    value: formatDateTime(jobDetail.value?.started_at),
    tone: jobDetail.value?.started_at ? 'success' : 'warning'
  },
  {
    label: 'Completed',
    value: formatDateTime(jobDetail.value?.completed_at),
    tone: jobDetail.value?.completed_at ? statusTone(jobDetail.value?.status) : 'warning'
  },
  {
    label: 'Updated',
    value: formatDateTime(jobDetail.value?.updated_at),
    tone: jobDetail.value?.updated_at ? statusTone(jobDetail.value?.status) : 'neutral'
  }
])
const syncStateItems = computed(() => {
  const status = syncJobDisplay.value?.status ?? 'idle'
  return [
    {
      label: 'Queued',
      value: status === 'queued' ? 'Active' : 'Waiting',
      tone: status === 'queued' ? 'warning' : 'neutral'
    },
    {
      label: 'Running',
      value: status === 'running' ? 'Active' : 'Waiting',
      tone: status === 'running' ? 'warning' : 'neutral'
    },
    {
      label: 'Completed',
      value: status === 'completed' ? 'Done' : 'Pending',
      tone: status === 'completed' ? 'success' : 'neutral'
    },
    {
      label: 'Failed',
      value: status === 'failed' || status === 'cancelled' ? 'Needs review' : 'Clear',
      tone: status === 'failed' || status === 'cancelled' ? 'danger' : 'neutral'
    }
  ]
})

const workerItems = computed(() => {
  const automation = setup.value?.worker_automation
  return automation?.required_workers.length
    ? automation.required_workers.filter((worker) => worker.includes('repo'))
    : ['repo sync worker']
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
        <p class="eyebrow">Repository</p>
        <h1>Snapshot operations</h1>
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
          class="button-primary"
          type="button"
          :disabled="!canRequestSync"
          @click="requestSync"
        >
          {{ syncState.isPending.value ? 'Queueing' : 'Re-sync' }}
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
      <article class="data-card">
        <p class="metric-label">Repository</p>
        <p class="metric-value">
          {{ repository ? `${repository.owner}/${repository.repo}` : 'Missing' }}
        </p>
        <p class="metric-note">{{ repository?.name ?? 'Create a GitHub connection in Setup' }}</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Latest sync</p>
        <p class="metric-value">{{ latestJob?.status ?? queuedSyncJob?.status ?? 'None' }}</p>
        <p class="metric-note">{{ latestJob?.id ?? queuedSyncJob?.job_id ?? 'No sync job queued' }}</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Snapshot</p>
        <p class="metric-value">{{ shortCommit(latestSnapshot?.commit_sha) }}</p>
        <p class="metric-note">{{ latestSnapshot?.branch ?? repository?.default_branch ?? 'No branch' }}</p>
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
            <span>Last sync job</span>
            <strong>{{ repository?.last_sync_job_id ?? 'No job recorded' }}</strong>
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
            <strong>{{ latestSnapshot?.commit_sha ?? 'No snapshot commit' }}</strong>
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
        <h2>Sync queue</h2>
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
            {{ jobDetailState.isPending.value ? 'Checking' : 'Refresh job' }}
          </button>
        </div>
      </div>

      <div class="workflow-state-strip">
        <div
          v-for="item in syncStateItems"
          :key="item.label"
          class="workflow-state-card"
        >
          <span class="state-dot" :class="`state-dot--${item.tone}`" />
          <div>
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </div>

      <div class="sync-queue-grid">
        <div class="queue-card">
          <span>Job ID</span>
          <strong>{{ syncJobDisplay?.id ?? 'No active sync request' }}</strong>
          <AppStatusPill
            :label="jobDetail?.job_type ?? 'repo_sync'"
            tone="neutral"
          />
        </div>
        <div class="queue-card">
          <span>Queue message</span>
          <strong>{{ syncJobDisplay?.messageId ?? 'No message yet' }}</strong>
          <AppStatusPill label="Local queue mode" tone="neutral" />
        </div>
        <div class="queue-card">
          <span>Worker model</span>
          <strong>Terminal-driven</strong>
          <AppStatusPill label="UI does not start workers" tone="neutral" />
        </div>
      </div>

      <div class="job-status-panel">
        <div
          v-for="item in jobLifecycleItems"
          :key="item.label"
          class="job-status-step"
        >
          <span class="state-dot" :class="`state-dot--${item.tone}`" />
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
        </div>
      </div>

      <div class="job-detail-grid">
        <div class="job-detail-row">
          <span>Resource</span>
          <strong>{{ jobDetail?.resource_type ?? latestJob?.resource_type ?? 'repository_connection' }}</strong>
        </div>
        <div class="job-detail-row">
          <span>Resource ID</span>
          <strong>{{ jobDetail?.resource_id ?? latestJob?.resource_id ?? repository?.id ?? 'Not available' }}</strong>
        </div>
        <div class="job-detail-row">
          <span>Error</span>
          <strong>{{ jobDetail?.error_message ?? latestJob?.error_message ?? 'None' }}</strong>
        </div>
        <div class="job-detail-row">
          <span>Payload</span>
          <strong>{{ jobDetail?.payload_json ?? 'Tracked by backend' }}</strong>
        </div>
      </div>

      <div class="worker-list sync-worker-list">
        <div v-for="worker in workerItems" :key="worker" class="worker-chip">
          {{ worker }}
        </div>
      </div>
    </div>
  </section>
</template>
