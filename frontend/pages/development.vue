<script setup lang="ts">
import { computed, onMounted, watch } from 'vue'
import type {
  GitHubConnectionResponse,
  HealthResponse,
  JobResponse,
  LokiConnectionResponse,
  ReadinessResponse,
  RuntimeStatusResponse,
  SetupStatusResponse,
  VersionResponse
} from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'
type WorkerRole = {
  id: string
  label: string
  description: string
}

const backend = useBackendApi()
const { isDevelopmentModeEnabled, setDevelopmentMode } = useDevelopmentMode()

const healthState = useClientAsyncState<HealthResponse>()
const readinessState = useClientAsyncState<ReadinessResponse>()
const versionState = useClientAsyncState<VersionResponse>()
const runtimeState = useClientAsyncState<RuntimeStatusResponse>()
const setupState = useClientAsyncState<SetupStatusResponse>()
const githubConnectionsState = useClientAsyncState<GitHubConnectionResponse[]>()
const lokiConnectionsState = useClientAsyncState<LokiConnectionResponse[]>()
const jobDetailState = useClientAsyncState<JobResponse>()

const setup = computed(() => setupState.data.value)
const runtime = computed(() => runtimeState.data.value)
const latestJob = computed(() => setup.value?.latest_repo_sync_job ?? null)
const latestSnapshot = computed(() => setup.value?.latest_repository_snapshot ?? null)
const githubConnections = computed(() => githubConnectionsState.data.value ?? [])
const lokiConnections = computed(() => lokiConnectionsState.data.value ?? [])
const jobDetail = computed(() => jobDetailState.data.value)

const isRefreshing = computed(
  () =>
    healthState.isPending.value ||
    readinessState.isPending.value ||
    versionState.isPending.value ||
    runtimeState.isPending.value ||
    setupState.isPending.value ||
    githubConnectionsState.isPending.value ||
    lokiConnectionsState.isPending.value ||
    jobDetailState.isPending.value
)

const pageTone = computed<StatusTone>(() => {
  if (
    healthState.isError.value ||
    readinessState.isError.value ||
    versionState.isError.value ||
    runtimeState.isError.value ||
    setupState.isError.value
  ) {
    return 'danger'
  }
  return isDevelopmentModeEnabled.value ? 'success' : 'neutral'
})

const pageStatusLabel = computed(() => {
  if (!isDevelopmentModeEnabled.value) {
    return 'Disabled'
  }
  if (isRefreshing.value) {
    return 'Refreshing'
  }
  if (pageTone.value === 'danger') {
    return 'Diagnostics unavailable'
  }
  return 'Diagnostics enabled'
})

const runtimeItems = computed(() => [
  ['Environment', runtime.value?.environment ?? 'unknown'],
  ['Queue mode', runtime.value?.queue_mode ?? 'unknown'],
  ['Queue configured', formatBoolean(runtime.value?.queue_configured)],
  ['Agent runtime', runtime.value?.agent_runtime ?? 'unknown'],
  ['Agent configured', formatBoolean(runtime.value?.agent_configured)],
  ['Storage mode', runtime.value?.storage_mode ?? 'unknown'],
  ['Storage configured', formatBoolean(runtime.value?.storage_configured)],
  ['Delivery mode', runtime.value?.delivery_mode ?? 'unknown'],
  ['Slack mode', runtime.value?.slack_delivery_mode ?? 'unknown'],
  ['Ticket mode', runtime.value?.ticket_delivery_mode ?? 'unknown'],
  ['Ticket provider', runtime.value?.ticket_provider ?? 'unknown'],
  ['Loki credentials', formatBoolean(runtime.value?.loki_credentials_configured)]
])

const serviceItems = computed(() => [
  ['Health status', healthState.data.value?.status ?? 'unknown'],
  ['Health service', healthState.data.value?.service ?? 'unknown'],
  ['Readiness status', readinessState.data.value?.status ?? 'unknown'],
  ['Database check', readinessState.data.value?.checks.database ?? 'unknown'],
  ['Runtime directories', readinessState.data.value?.checks.runtime_directories ?? 'unknown'],
  ['App name', versionState.data.value?.app_name ?? runtime.value?.app_name ?? 'unknown'],
  ['App version', versionState.data.value?.app_version ?? runtime.value?.app_version ?? 'unknown'],
  ['API version', versionState.data.value?.api_version ?? runtime.value?.api_version ?? 'unknown']
])

const readinessItems = computed(() => {
  const readiness = setup.value?.readiness
  return [
    ['Backend ready', formatBoolean(readiness?.backend_ready)],
    ['Repository configured', formatBoolean(readiness?.repository_configured)],
    ['Loki configured', formatBoolean(readiness?.loki_configured)],
    ['Loki credentials configured', formatBoolean(readiness?.loki_credentials_configured)],
    ['Repository synced', formatBoolean(readiness?.repository_synced)],
    ['Snapshot files available', formatBoolean(readiness?.repository_snapshot_files_available)],
    ['Detection ready', formatBoolean(readiness?.detection_ready)],
    ['Analysis ready', formatBoolean(readiness?.analysis_ready)],
    ['Delivery ready', formatBoolean(readiness?.delivery_ready)],
    ['Full workflow ready', formatBoolean(readiness?.full_workflow_ready)]
  ]
})

const repositoryItems = computed(() => [
  ['Connection ID', setup.value?.repository?.id ?? 'not configured'],
  ['Repository', setup.value?.repository ? `${setup.value.repository.owner}/${setup.value.repository.repo}` : 'not configured'],
  ['Default branch', setup.value?.repository?.default_branch ?? 'unknown'],
  ['Connection status', setup.value?.repository?.connection_status ?? 'unknown'],
  ['Last sync job ID', setup.value?.repository?.last_sync_job_id ?? 'none'],
  ['Snapshot ID', latestSnapshot.value?.id ?? 'none'],
  ['Snapshot commit', latestSnapshot.value?.commit_sha ?? 'none'],
  ['Snapshot status', latestSnapshot.value?.status ?? 'none'],
  ['Snapshot error', latestSnapshot.value?.error_message ?? 'none']
])

const jobItems = computed(() => [
  ['Job ID', jobDetail.value?.id ?? latestJob.value?.id ?? 'none'],
  ['Job type', jobDetail.value?.job_type ?? latestJob.value?.job_type ?? 'none'],
  ['Job status', jobDetail.value?.status ?? latestJob.value?.status ?? 'none'],
  ['Resource type', jobDetail.value?.resource_type ?? latestJob.value?.resource_type ?? 'none'],
  ['Resource ID', jobDetail.value?.resource_id ?? latestJob.value?.resource_id ?? 'none'],
  ['Queue message ID', jobDetail.value?.sqs_message_id ?? 'none'],
  ['Created', formatDateTime(jobDetail.value?.created_at ?? latestJob.value?.created_at)],
  ['Started', formatDateTime(jobDetail.value?.started_at ?? latestJob.value?.started_at)],
  ['Completed', formatDateTime(jobDetail.value?.completed_at ?? latestJob.value?.completed_at)],
  ['Updated', formatDateTime(jobDetail.value?.updated_at ?? latestJob.value?.updated_at)],
  ['Error', jobDetail.value?.error_message ?? latestJob.value?.error_message ?? 'none']
])

const connectionRows = computed(() => [
  ...githubConnections.value.map((connection) => ({
    id: connection.id,
    type: 'GitHub',
    name: connection.name,
    detail: `${connection.owner}/${connection.repo}`,
    status: connection.connection_status,
    updatedAt: connection.updated_at
  })),
  ...lokiConnections.value.map((connection) => ({
    id: connection.id,
    type: 'Loki',
    name: connection.name,
    detail: connection.base_url,
    status: connection.connection_status,
    updatedAt: connection.updated_at
  }))
])

const workerRoleCatalog: Record<string, WorkerRole> = {
  repo_sync_worker: {
    id: 'repo_sync_worker',
    label: 'Repository sync',
    description: 'Syncs the configured GitHub repository and creates code snapshots.'
  },
  loki_detection_worker: {
    id: 'loki_detection_worker',
    label: 'Log detection',
    description: 'Scans Loki logs and creates or updates incidents.'
  },
  incident_analysis_worker: {
    id: 'incident_analysis_worker',
    label: 'Incident analysis',
    description: 'Generates summaries, root cause, evidence, and recommended actions.'
  },
  incident_delivery_worker: {
    id: 'incident_delivery_worker',
    label: 'Delivery',
    description: 'Sends Slack notifications and ticket updates.'
  }
}

const workerRoleItems = computed<WorkerRole[]>(() => {
  const automation = setup.value?.worker_automation
  const workerIds = automation?.required_workers.length
    ? automation.required_workers
    : [
        'repo_sync_worker',
        'loki_detection_worker',
        'incident_analysis_worker',
        'incident_delivery_worker'
      ]

  return workerIds.map((workerId) => workerRoleCatalog[workerId] ?? {
    id: workerId,
    label: formatWorkerName(workerId),
    description: 'Runs a configured background automation task.'
  })
})

async function refreshDevelopment() {
  if (!isDevelopmentModeEnabled.value) {
    return
  }

  const setupResult = await Promise.all([
    healthState.execute(() => backend.getHealth()),
    readinessState.execute(() => backend.getReadiness()),
    versionState.execute(() => backend.getVersion()),
    runtimeState.execute(() => backend.getRuntimeStatus()),
    setupState.execute(() => backend.getSetupStatus()),
    githubConnectionsState.execute(() => backend.listGitHubConnections()),
    lokiConnectionsState.execute(() => backend.listLokiConnections())
  ])

  await refreshLatestJob(setupResult[4] ?? setup.value)
}

async function refreshLatestJob(currentSetup = setup.value) {
  const repoId = currentSetup?.repository?.id
  const jobId = currentSetup?.latest_repo_sync_job?.id ?? currentSetup?.repository?.last_sync_job_id
  if (!jobId) {
    jobDetailState.reset()
    return
  }

  await jobDetailState.execute(() =>
    repoId ? backend.getRepoSyncJob(repoId, jobId) : backend.getJob(jobId)
  )
}

function formatBoolean(value?: boolean | null): string {
  if (value === undefined || value === null) {
    return 'unknown'
  }
  return value ? 'true' : 'false'
}

function formatWorkerMode(value?: string | null): string {
  if (!value) {
    return 'Unknown'
  }
  if (value === 'cloud') {
    return 'Cloud'
  }
  return 'Terminal driven'
}

function formatWorkerName(value: string): string {
  return value
    .split(/[-_\s]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function formatDateTime(value?: string | null): string {
  if (!value) {
    return 'none'
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  }).format(new Date(value))
}

function statusTone(status?: string | null): StatusTone {
  if (!status || status === 'none' || status === 'unknown') {
    return 'neutral'
  }
  if (['ok', 'ready', 'completed', 'sent', 'true'].includes(status)) {
    return 'success'
  }
  if (['failed', 'cancelled', 'false'].includes(status)) {
    return 'danger'
  }
  return 'warning'
}

watch(isDevelopmentModeEnabled, (enabled) => {
  if (enabled) {
    void refreshDevelopment()
  }
})

onMounted(() => {
  if (isDevelopmentModeEnabled.value) {
    void refreshDevelopment()
  }
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <p class="eyebrow">Development Mode</p>
        <h1>Runtime diagnostics</h1>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
        <button
          class="button-secondary"
          type="button"
          @click="setDevelopmentMode(!isDevelopmentModeEnabled)"
        >
          {{ isDevelopmentModeEnabled ? 'Disable' : 'Enable' }}
        </button>
        <button
          v-if="isDevelopmentModeEnabled"
          class="button-secondary"
          type="button"
          :disabled="isRefreshing"
          @click="refreshDevelopment"
        >
          {{ isRefreshing ? 'Refreshing' : 'Refresh' }}
        </button>
      </div>
    </header>

    <article v-if="!isDevelopmentModeEnabled" class="glass-panel">
      <div class="empty-state-row">
        Development diagnostics are disabled.
      </div>
    </article>

    <template v-else>
      <div
        v-if="
          healthState.error.value ||
          readinessState.error.value ||
          versionState.error.value ||
          runtimeState.error.value ||
          setupState.error.value ||
          githubConnectionsState.error.value ||
          lokiConnectionsState.error.value ||
          jobDetailState.error.value
        "
        class="alert-panel alert-panel--danger"
      >
        <strong>Diagnostic request failed</strong>
        <span>
          {{
            jobDetailState.error.value?.message ??
            lokiConnectionsState.error.value?.message ??
            githubConnectionsState.error.value?.message ??
            setupState.error.value?.message ??
            runtimeState.error.value?.message ??
            versionState.error.value?.message ??
            readinessState.error.value?.message ??
            healthState.error.value?.message
          }}
        </span>
      </div>

      <div class="dashboard-grid dashboard-grid--four">
        <article class="data-card">
          <p class="metric-label">Queue</p>
          <p class="metric-value">{{ runtime?.queue_mode ?? 'unknown' }}</p>
          <p class="metric-note">Configured: {{ formatBoolean(runtime?.queue_configured) }}</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Agent</p>
          <p class="metric-value">{{ runtime?.agent_runtime ?? 'unknown' }}</p>
          <p class="metric-note">Configured: {{ formatBoolean(runtime?.agent_configured) }}</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Storage</p>
          <p class="metric-value">{{ runtime?.storage_mode ?? 'unknown' }}</p>
          <p class="metric-note">Configured: {{ formatBoolean(runtime?.storage_configured) }}</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Worker mode</p>
          <p class="metric-value">{{ formatWorkerMode(setup?.worker_automation.execution_mode) }}</p>
          <p class="metric-note">Background runtime model</p>
        </article>
      </div>

      <div class="setup-grid">
        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Runtime settings</h2>
            <AppStatusPill :label="runtime?.delivery_mode ?? 'unknown'" tone="neutral" />
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in runtimeItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Service checks</h2>
            <AppStatusPill
              :label="readinessState.data.value?.status ?? healthState.data.value?.status ?? 'unknown'"
              :tone="statusTone(readinessState.data.value?.status ?? healthState.data.value?.status)"
            />
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in serviceItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>
      </div>

      <div class="setup-grid">
        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Readiness flags</h2>
            <AppStatusPill
              :label="formatBoolean(setup?.readiness.full_workflow_ready)"
              :tone="statusTone(formatBoolean(setup?.readiness.full_workflow_ready))"
            />
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in readinessItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Repository internals</h2>
            <AppStatusPill
              :label="latestSnapshot?.status ?? latestJob?.status ?? 'unknown'"
              :tone="statusTone(latestSnapshot?.status ?? latestJob?.status)"
            />
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in repositoryItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>
      </div>

      <article class="glass-panel">
        <div class="section-heading">
          <h2>Connection records</h2>
          <AppStatusPill :label="String(connectionRows.length)" tone="neutral" />
        </div>
        <div v-if="connectionRows.length === 0" class="empty-state-row state-empty-row">
          No connection records returned by the backend.
        </div>
        <div v-else class="diagnostic-table">
          <div class="diagnostic-row diagnostic-row--head">
            <span>Type</span>
            <span>Name</span>
            <span>Detail</span>
            <span>Status</span>
            <span>ID</span>
            <span>Updated</span>
          </div>
          <div
            v-for="connection in connectionRows"
            :key="connection.id"
            class="diagnostic-row"
          >
            <span>{{ connection.type }}</span>
            <span>{{ connection.name }}</span>
            <span>{{ connection.detail }}</span>
            <span>{{ connection.status }}</span>
            <code>{{ connection.id }}</code>
            <span>{{ formatDateTime(connection.updatedAt) }}</span>
          </div>
        </div>
      </article>

      <div class="setup-grid">
        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Latest job</h2>
            <div class="section-actions">
              <AppStatusPill
                :label="jobDetail?.status ?? latestJob?.status ?? 'none'"
                :tone="statusTone(jobDetail?.status ?? latestJob?.status)"
              />
              <button
                class="button-secondary"
                type="button"
                :disabled="jobDetailState.isPending.value || !latestJob"
                @click="refreshLatestJob()"
              >
                {{ jobDetailState.isPending.value ? 'Checking' : 'Refresh job' }}
              </button>
            </div>
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in jobItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Worker model</h2>
            <AppStatusPill
              :label="formatWorkerMode(setup?.worker_automation.execution_mode)"
              tone="neutral"
            />
          </div>
          <div class="worker-mode-summary">
            <span>Worker mode</span>
            <strong>{{ formatWorkerMode(setup?.worker_automation.execution_mode) }}</strong>
          </div>
          <div class="worker-role-list">
            <div v-for="worker in workerRoleItems" :key="worker.id" class="worker-role-card">
              <strong>{{ worker.label }}</strong>
              <p>{{ worker.description }}</p>
            </div>
          </div>
        </article>
      </div>
    </template>
  </section>
</template>
