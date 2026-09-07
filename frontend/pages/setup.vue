<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type {
  GitHubConnectionResponse,
  HealthResponse,
  LokiDetectionMode,
  LokiConnectionResponse,
  ReadinessResponse,
  SetupStatusResponse
} from '~/types/api'

type ReadinessTone = 'neutral' | 'success' | 'warning' | 'danger'
type ReadinessCardKey =
  | 'system'
  | 'repository'
  | 'snapshot'
  | 'log-source'
  | 'delivery'
  | 'workflow'

type ReadinessItem = {
  key?: ReadinessCardKey
  label: string
  value: string
  tone: ReadinessTone
  note?: string
}

type ReadinessDetailItem = {
  label: string
  value: string
  tone: ReadinessTone
  note?: string
}

type ConnectionValidationErrors = Record<string, string>

type LokiDetectionModeOption = {
  value: LokiDetectionMode
  label: string
  description: string
}

const backend = useBackendApi()
const healthState = useClientAsyncState<HealthResponse>()
const readinessState = useClientAsyncState<ReadinessResponse>()
const setupState = useClientAsyncState<SetupStatusResponse>()
const githubConnectionsState = useClientAsyncState<GitHubConnectionResponse[]>()
const createGitHubState = useClientAsyncState<GitHubConnectionResponse>()
const lokiConnectionsState = useClientAsyncState<LokiConnectionResponse[]>()
const createLokiState = useClientAsyncState<LokiConnectionResponse>()
const updateLokiState = useClientAsyncState<LokiConnectionResponse>()

const githubName = ref('')
const githubOwner = ref('')
const githubRepo = ref('')
const githubDefaultBranch = ref('main')
const lokiName = ref('')
const lokiBaseUrl = ref('')
const lokiDefaultQuery = ref('')
const lokiDefaultDetectionMode = ref<LokiDetectionMode>('query_plus_heuristics')
const lokiEnvironment = ref('development')
const showLokiQueryHelp = ref(false)
const editingLokiConnectionId = ref<string | null>(null)
const editLokiDefaultQuery = ref('')
const editLokiDefaultDetectionMode = ref<LokiDetectionMode>('query_plus_heuristics')
const expandedReadinessKey = ref<ReadinessCardKey | null>(null)

const lokiDetectionModeOptions: LokiDetectionModeOption[] = [
  {
    value: 'query_plus_heuristics',
    label: 'Detect failures',
    description: 'Uses the default query, then keeps failure-like logs for incident detection.'
  },
  {
    value: 'query_only',
    label: 'Use exact query',
    description: 'Uses every log matching the default query as incident evidence.'
  }
]

const isRefreshing = computed(
  () =>
    healthState.isPending.value ||
    readinessState.isPending.value ||
    setupState.isPending.value ||
    githubConnectionsState.isPending.value ||
    lokiConnectionsState.isPending.value
)

const setup = computed(() => setupState.data.value)
const githubConnections = computed(() => githubConnectionsState.data.value ?? [])
const lokiConnections = computed(() => lokiConnectionsState.data.value ?? [])
const isCreatingGitHub = computed(() => createGitHubState.isPending.value)
const isCreatingLoki = computed(() => createLokiState.isPending.value)
const isUpdatingLoki = computed(() => updateLokiState.isPending.value)

const githubValidationErrors = computed<ConnectionValidationErrors>(() => {
  const errors: ConnectionValidationErrors = {}
  const name = githubName.value.trim()
  const owner = githubOwner.value.trim()
  const repo = githubRepo.value.trim()
  const branch = githubDefaultBranch.value.trim()

  if (!name) {
    errors.name = 'Connection name is required.'
  } else if (name.length > 200) {
    errors.name = 'Connection name must be 200 characters or fewer.'
  }

  if (!owner) {
    errors.owner = 'GitHub owner is required.'
  } else if (!isValidGitHubOwner(owner)) {
    errors.owner = 'Use a valid GitHub owner or organization name.'
  }

  if (!repo) {
    errors.repo = 'Repository name is required.'
  } else if (!isValidGitHubRepo(repo)) {
    errors.repo = 'Use a valid GitHub repository name.'
  }

  if (!branch) {
    errors.branch = 'Branch name is required.'
  } else if (!isValidGitRefName(branch)) {
    errors.branch = 'Use a valid Git branch name.'
  }

  return errors
})

const lokiValidationErrors = computed<ConnectionValidationErrors>(() => {
  const errors: ConnectionValidationErrors = {}
  const name = lokiName.value.trim()
  const baseUrl = lokiBaseUrl.value.trim()
  const query = lokiDefaultQuery.value.trim()
  const environment = lokiEnvironment.value.trim()

  if (!name) {
    errors.name = 'Connection name is required.'
  } else if (name.length > 200) {
    errors.name = 'Connection name must be 200 characters or fewer.'
  }

  if (!baseUrl) {
    errors.baseUrl = 'Loki base URL is required.'
  } else if (!isValidLokiBaseUrl(baseUrl)) {
    errors.baseUrl = 'Use a valid HTTP(S) Loki or Grafana Cloud Loki URL.'
  }

  if (!environment) {
    errors.environment = 'Environment is required.'
  } else if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(environment)) {
    errors.environment = 'Use letters, numbers, dots, dashes, or underscores.'
  }

  if (!query) {
    errors.query = 'Default LogQL query is required.'
  } else if (!isLikelyLogQlSelector(query)) {
    errors.query = 'Use a Loki label selector such as {service_name="demo-order-service"}.'
  }

  return errors
})

const lokiEditValidationErrors = computed<ConnectionValidationErrors>(() => {
  const errors: ConnectionValidationErrors = {}
  const query = editLokiDefaultQuery.value.trim()

  if (!query) {
    errors.query = 'Default LogQL query is required.'
  } else if (!isLikelyLogQlSelector(query)) {
    errors.query = 'Use a Loki label selector such as {service_name="demo-order-service"}.'
  }

  return errors
})

const shouldShowGitHubValidation = computed(
  () =>
    githubName.value.trim().length > 0 ||
    githubOwner.value.trim().length > 0 ||
    githubRepo.value.trim().length > 0 ||
    githubDefaultBranch.value.trim() !== 'main'
)

const shouldShowLokiValidation = computed(
  () =>
    lokiName.value.trim().length > 0 ||
    lokiBaseUrl.value.trim().length > 0 ||
    lokiDefaultQuery.value.trim().length > 0 ||
    lokiDefaultDetectionMode.value !== 'query_plus_heuristics' ||
    lokiEnvironment.value.trim() !== 'development'
)

const canCreateGitHubConnection = computed(
  () =>
    Object.keys(githubValidationErrors.value).length === 0 &&
    !isCreatingGitHub.value
)

const canCreateLokiConnection = computed(
  () =>
    Object.keys(lokiValidationErrors.value).length === 0 &&
    !isCreatingLoki.value
)

const canUpdateLokiDefaults = computed(
  () =>
    Boolean(editingLokiConnectionId.value) &&
    Object.keys(lokiEditValidationErrors.value).length === 0 &&
    !isUpdatingLoki.value
)

const pageTone = computed(() => {
  if (healthState.isError.value || readinessState.isError.value || setupState.isError.value) {
    return 'danger'
  }
  return setup.value?.readiness.full_workflow_ready ? 'success' : 'warning'
})

const pageStatusLabel = computed(() => {
  if (isRefreshing.value) {
    return 'Refreshing'
  }
  if (pageTone.value === 'danger') {
    return 'System unavailable'
  }
  return setup.value?.readiness.full_workflow_ready ? 'Workflow ready' : 'Workflow pending'
})

const selectedLokiDetectionMode = computed(
  () =>
    lokiDetectionModeOptions.find(
      (option) => option.value === lokiDefaultDetectionMode.value
    ) ?? lokiDetectionModeOptions[0]
)

const readinessItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  const healthOk = healthState.data.value?.status === 'ok'
  const systemReady = healthOk && Boolean(current?.readiness.backend_ready)
  const workflowReady = Boolean(current?.readiness.full_workflow_ready)
  const repositoryReady = Boolean(current?.readiness.repository_configured)
  const logConnectionReady = Boolean(
    current?.readiness.loki_configured && current?.readiness.loki_credentials_configured
  )
  const snapshotReady = Boolean(
    current?.readiness.repository_synced &&
    current?.readiness.repository_snapshot_files_available
  )
  const deliveryReady = Boolean(current?.readiness.delivery_ready)

  return [
    {
      key: 'system',
      label: 'System',
      value: systemReady ? 'Reachable' : isRefreshing.value ? 'Checking' : 'Unavailable',
      tone: systemReady ? 'success' : healthState.isError.value ? 'danger' : 'warning',
      note: systemReady
        ? 'Backend API, queue, and storage are available.'
        : 'Backend reachability, queue, or storage needs attention.'
    },
    {
      key: 'repository',
      label: 'Code Repository',
      value: repositoryReady ? 'Configured' : isRefreshing.value ? 'Checking' : 'Missing',
      tone: repositoryReady ? 'success' : 'warning',
      note: current?.repository
        ? `${current.repository.owner}/${current.repository.repo} on ${current.repository.default_branch}`
        : 'Repository connection is required for code-aware analysis.'
    },
    {
      key: 'snapshot',
      label: 'Repository Snapshot',
      value: snapshotReady ? 'Available' : isRefreshing.value ? 'Checking' : 'Not synced',
      tone: snapshotReady ? 'success' : 'warning',
      note: snapshotReady
        ? 'Latest synced code snapshot is available for analysis.'
        : 'Run repository sync before analysis can use code context.'
    },
    {
      key: 'log-source',
      label: 'Log Source',
      value: logConnectionReady
        ? 'Connected'
        : current?.readiness.loki_configured
          ? 'Needs access'
          : isRefreshing.value
            ? 'Checking'
            : 'Missing',
      tone: logConnectionReady ? 'success' : 'warning',
      note: logConnectionReady
        ? 'Loki-compatible source and credentials are ready.'
        : 'Log detection needs a Loki-compatible source and backend credentials.'
    },
    {
      key: 'delivery',
      label: 'Delivery',
      value: deliveryReady ? 'Ready' : isRefreshing.value ? 'Checking' : 'Not ready',
      tone: deliveryReady ? 'success' : 'warning',
      note: deliveryReady
        ? 'Slack and ticket delivery are configured.'
        : 'Slack and ticket delivery must both be configured.'
    },
    {
      key: 'workflow',
      label: 'Workflow',
      value: workflowReady ? 'Ready' : isRefreshing.value ? 'Checking' : 'Needs setup',
      tone: workflowReady ? 'success' : 'warning',
      note: workflowReadinessNote(current)
    }
  ]
})

function readinessDetailsFor(key?: ReadinessCardKey): ReadinessDetailItem[] {
  const current = setup.value

  if (!current) {
    return [
      {
        label: 'Status',
        value: isRefreshing.value ? 'Checking' : 'Unavailable',
        tone: setupState.isError.value ? 'danger' : 'warning',
        note: 'Readiness details load from the backend setup status.'
      }
    ]
  }

  if (key === 'system') {
    return [
      {
        label: 'Backend API',
        value: healthState.data.value?.status === 'ok' ? 'Reachable' : 'Unavailable',
        tone: healthState.data.value?.status === 'ok' ? 'success' : 'danger'
      },
      {
        label: 'Queue',
        value: current.runtime.queue_configured ? 'Configured' : 'Not configured',
        tone: current.runtime.queue_configured ? 'success' : 'warning'
      },
      {
        label: 'Storage',
        value: current.runtime.storage_configured ? 'Configured' : 'Not configured',
        tone: current.runtime.storage_configured ? 'success' : 'warning'
      }
    ]
  }

  if (key === 'repository') {
    return [
      {
        label: 'Connection',
        value: current.readiness.repository_configured ? 'Configured' : 'Missing',
        tone: current.readiness.repository_configured ? 'success' : 'warning'
      },
      {
        label: 'Repository',
        value: current.repository
          ? `${current.repository.owner}/${current.repository.repo}`
          : 'Not configured',
        tone: current.repository ? 'success' : 'warning'
      },
      {
        label: 'Branch',
        value: current.repository?.default_branch ?? 'Not configured',
        tone: current.repository?.default_branch ? 'success' : 'warning'
      },
      {
        label: 'Status',
        value: current.repository?.connection_status ?? 'Not configured',
        tone: current.readiness.repository_configured ? 'success' : 'warning'
      }
    ]
  }

  if (key === 'snapshot') {
    return [
      {
        label: 'Sync job',
        value: current.latest_repo_sync_job?.status ?? 'Not started',
        tone: jobTone(current.latest_repo_sync_job?.status)
      },
      {
        label: 'Snapshot',
        value: current.readiness.repository_synced ? 'Available' : 'Missing',
        tone: current.readiness.repository_synced ? 'success' : 'warning'
      },
      {
        label: 'Files',
        value: current.readiness.repository_snapshot_files_available ? 'Available' : 'Unavailable',
        tone: current.readiness.repository_snapshot_files_available ? 'success' : 'warning'
      },
      {
        label: 'Commit',
        value: shortCommit(current.latest_repository_snapshot?.commit_sha) ?? 'Not available',
        tone: current.latest_repository_snapshot?.commit_sha ? 'success' : 'warning'
      }
    ]
  }

  if (key === 'log-source') {
    return [
      {
        label: 'Connection',
        value: current.readiness.loki_configured ? 'Configured' : 'Missing',
        tone: current.readiness.loki_configured ? 'success' : 'warning'
      },
      {
        label: 'Access',
        value: current.readiness.loki_credentials_configured ? 'Ready' : 'Needs credentials',
        tone: current.readiness.loki_credentials_configured ? 'success' : 'warning'
      },
      {
        label: 'Source',
        value: current.loki?.name ?? 'Not configured',
        tone: current.loki ? 'success' : 'warning'
      },
      {
        label: 'Environment',
        value: current.loki?.environment ?? 'Not configured',
        tone: current.loki?.environment ? 'success' : 'warning'
      }
    ]
  }

  if (key === 'delivery') {
    return [
      {
        label: 'Slack',
        value: current.slack.configured ? 'Configured' : 'Pending',
        tone: current.slack.configured ? 'success' : 'warning'
      },
      {
        label: 'Ticket',
        value: current.ticket.configured ? 'Configured' : 'Pending',
        tone: current.ticket.configured ? 'success' : 'warning'
      },
      {
        label: 'Slack target',
        value: current.slack.target ?? 'Not configured',
        tone: current.slack.target ? 'success' : 'warning'
      },
      {
        label: 'Ticket target',
        value: current.ticket.target ?? 'Not configured',
        tone: current.ticket.target ? 'success' : 'warning'
      }
    ]
  }

  return [
    {
      label: 'Detection',
      value: current.readiness.detection_ready ? 'Ready' : 'Pending',
      tone: current.readiness.detection_ready ? 'success' : 'warning'
    },
    {
      label: 'Analysis',
      value: current.readiness.analysis_ready ? 'Ready' : 'Pending',
      tone: current.readiness.analysis_ready ? 'success' : 'warning'
    },
    {
      label: 'Delivery',
      value: current.readiness.delivery_ready ? 'Ready' : 'Pending',
      tone: current.readiness.delivery_ready ? 'success' : 'warning'
    },
    {
      label: 'End-to-end workflow',
      value: current.readiness.full_workflow_ready ? 'Ready' : 'Needs setup',
      tone: current.readiness.full_workflow_ready ? 'success' : 'warning',
      note: workflowReadinessNote(current)
    }
  ]
}

const setupProgressItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  const systemReady = healthState.data.value?.status === 'ok' && Boolean(current?.readiness.backend_ready)
  const repositoryReady = Boolean(current?.readiness.repository_configured)
  const snapshotReady = Boolean(
    current?.readiness.repository_synced &&
    current?.readiness.repository_snapshot_files_available
  )
  const logSourceReady = Boolean(
    current?.readiness.loki_configured && current?.readiness.loki_credentials_configured
  )
  const deliveryReady = Boolean(current?.readiness.delivery_ready)
  const workflowReady = Boolean(current?.readiness.full_workflow_ready)

  return [
    {
      label: 'System reachable',
      value: systemReady ? 'Ready' : isRefreshing.value ? 'Checking' : 'Needs attention',
      tone: systemReady ? 'success' : healthState.isError.value ? 'danger' : 'warning'
    },
    {
      label: 'Repository connected',
      value: repositoryReady ? 'Configured' : isRefreshing.value ? 'Checking' : 'Missing',
      tone: repositoryReady ? 'success' : 'warning'
    },
    {
      label: 'Snapshot synced',
      value: snapshotReady ? 'Available' : isRefreshing.value ? 'Checking' : 'Not synced',
      tone: snapshotReady ? 'success' : 'warning'
    },
    {
      label: 'Log source connected',
      value: logSourceReady
        ? 'Ready'
        : current?.readiness.loki_configured
          ? 'Needs access'
          : isRefreshing.value
            ? 'Checking'
            : 'Missing',
      tone: logSourceReady ? 'success' : 'warning'
    },
    {
      label: 'Delivery configured',
      value: deliveryReady ? 'Ready' : isRefreshing.value ? 'Checking' : 'Pending',
      tone: deliveryReady ? 'success' : 'warning'
    },
    {
      label: 'Workflow ready',
      value: workflowReady ? 'Ready' : isRefreshing.value ? 'Checking' : 'Needs setup',
      tone: workflowReady ? 'success' : 'warning'
    }
  ]
})

async function refreshSetup() {
  await Promise.all([
    healthState.execute(() => backend.getHealth()),
    readinessState.execute(() => backend.getReadiness()),
    setupState.execute(() => backend.getSetupStatus()),
    githubConnectionsState.execute(() => backend.listGitHubConnections()),
    lokiConnectionsState.execute(() => backend.listLokiConnections())
  ])
}

function toggleReadinessDetails(key?: ReadinessCardKey) {
  if (!key) {
    return
  }

  expandedReadinessKey.value = expandedReadinessKey.value === key ? null : key
}

async function createGitHubConnection() {
  if (!canCreateGitHubConnection.value) {
    return
  }

  const created = await createGitHubState.execute(() =>
    backend.createGitHubConnection({
      name: githubName.value.trim(),
      owner: githubOwner.value.trim(),
      repo: githubRepo.value.trim(),
      default_branch: githubDefaultBranch.value.trim() || undefined
    })
  )

  if (!created) {
    return
  }

  githubName.value = ''
  githubOwner.value = ''
  githubRepo.value = ''
  githubDefaultBranch.value = created.default_branch || 'main'
  await refreshSetup()
}

async function createLokiConnection() {
  if (!canCreateLokiConnection.value) {
    return
  }

  const created = await createLokiState.execute(() =>
    backend.createLokiConnection({
      name: lokiName.value.trim(),
      base_url: lokiBaseUrl.value.trim(),
      default_query: lokiDefaultQuery.value.trim(),
      default_detection_mode: lokiDefaultDetectionMode.value,
      environment: lokiEnvironment.value.trim() || undefined
    })
  )

  if (!created) {
    return
  }

  lokiName.value = ''
  lokiBaseUrl.value = ''
  lokiDefaultQuery.value = ''
  lokiDefaultDetectionMode.value = created.default_detection_mode || 'query_plus_heuristics'
  lokiEnvironment.value = created.environment || 'development'
  await refreshSetup()
}

function startEditLokiDefaults(connection: LokiConnectionResponse) {
  updateLokiState.reset()
  editingLokiConnectionId.value = connection.id
  editLokiDefaultQuery.value = connection.default_query
  editLokiDefaultDetectionMode.value =
    connection.default_detection_mode || 'query_plus_heuristics'
}

function cancelEditLokiDefaults() {
  updateLokiState.reset()
  editingLokiConnectionId.value = null
  editLokiDefaultQuery.value = ''
  editLokiDefaultDetectionMode.value = 'query_plus_heuristics'
}

async function saveLokiDefaults() {
  const connectionId = editingLokiConnectionId.value
  if (!connectionId || !canUpdateLokiDefaults.value) {
    return
  }

  const updated = await updateLokiState.execute(() =>
    backend.updateLokiConnectionDefaults(connectionId, {
      default_query: editLokiDefaultQuery.value.trim(),
      default_detection_mode: editLokiDefaultDetectionMode.value
    })
  )

  if (!updated) {
    return
  }

  cancelEditLokiDefaults()
  await refreshSetup()
}

function workflowReadinessNote(current?: SetupStatusResponse | null): string {
  if (!current) {
    return 'Checking detection, analysis, and delivery prerequisites.'
  }
  if (current.readiness.full_workflow_ready) {
    return 'Detection, analysis, and delivery are configured end to end.'
  }
  if (!current.readiness.repository_configured) {
    return 'Repository connection is missing.'
  }
  if (!current.readiness.repository_synced) {
    return 'Repository snapshot is missing.'
  }
  if (!current.readiness.repository_snapshot_files_available) {
    return 'Repository snapshot files are unavailable.'
  }
  if (!current.readiness.loki_configured) {
    return 'Log source connection is missing.'
  }
  if (!current.readiness.loki_credentials_configured) {
    return 'Log source credentials are missing in the backend.'
  }
  if (!current.readiness.analysis_ready) {
    return 'Agent runtime is not ready.'
  }
  if (!current.readiness.delivery_ready) {
    return 'Slack or ticket delivery is incomplete.'
  }
  return 'Setup is incomplete.'
}

function isValidGitHubOwner(value: string): boolean {
  return /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$/.test(value)
}

function isValidGitHubRepo(value: string): boolean {
  return (
    value.length <= 100 &&
    value !== '.' &&
    value !== '..' &&
    /^[A-Za-z0-9._-]+$/.test(value)
  )
}

function isValidGitRefName(value: string): boolean {
  return (
    value.length <= 200 &&
    !value.startsWith('/') &&
    !value.endsWith('/') &&
    !value.endsWith('.') &&
    !value.includes('//') &&
    !value.includes('..') &&
    !value.includes('@{') &&
    !/[~^:?*[\\\]\s]/.test(value)
  )
}

function isValidLokiBaseUrl(value: string): boolean {
  try {
    const parsedUrl = new URL(value)
    const hostname = parsedUrl.hostname.toLowerCase()
    const pathname = parsedUrl.pathname.toLowerCase()
    const isHttp = parsedUrl.protocol === 'https:' || parsedUrl.protocol === 'http:'
    const looksLikeLoki =
      hostname.includes('grafana.net') ||
      hostname.includes('loki') ||
      pathname.includes('/loki')

    return isHttp && Boolean(parsedUrl.hostname) && looksLikeLoki
  } catch {
    return false
  }
}

function isLikelyLogQlSelector(value: string): boolean {
  return /^\{[^{}=]+="[^"]+"\}$/.test(value) || /^\{.+\}$/.test(value)
}

function jobTone(status?: string | null): ReadinessTone {
  if (!status) {
    return 'warning'
  }
  if (status === 'completed' || status === 'sent') {
    return 'success'
  }
  if (status === 'failed' || status === 'cancelled') {
    return 'danger'
  }
  return 'warning'
}

function shortCommit(commitSha?: string | null): string | null {
  return commitSha ? commitSha.slice(0, 12) : null
}

function lokiDetectionModeLabel(mode?: LokiDetectionMode | null): string {
  return (
    lokiDetectionModeOptions.find((option) => option.value === mode)?.label ??
    'Detect failures'
  )
}

function formatConnectionDate(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  }).format(new Date(value))
}

onMounted(() => {
  void refreshSetup()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <h1>Readiness control</h1>
        <p class="page-intro">
          Configure the connections and prerequisites needed to detect, analyze, and deliver incidents.
        </p>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
        <button
          class="button-secondary"
          type="button"
          :disabled="isRefreshing"
          @click="refreshSetup"
        >
          Refresh
        </button>
      </div>
    </header>

    <div class="dashboard-grid dashboard-grid--three">
      <article
        v-for="item in readinessItems"
        :key="item.key"
        class="data-card readiness-summary-card readiness-summary-card--selectable"
        :class="{ 'readiness-summary-card--active': item.key === expandedReadinessKey }"
      >
        <button
          class="readiness-card-toggle"
          type="button"
          :aria-expanded="item.key === expandedReadinessKey"
          @click="toggleReadinessDetails(item.key)"
        >
          <div class="readiness-card-header">
            <span class="state-dot" :class="`state-dot--${item.tone}`" />
            <p class="metric-label">{{ item.label }}</p>
          </div>
          <p class="metric-value">{{ item.value }}</p>
          <p v-if="item.note" class="metric-note">{{ item.note }}</p>
          <span class="readiness-card-action">
            {{ item.key === expandedReadinessKey ? 'Hide details' : 'View details' }}
          </span>
        </button>

        <div
          v-if="item.key === expandedReadinessKey"
          class="readiness-card-details"
          :aria-label="`${item.label} readiness details`"
        >
          <div
            v-for="detail in readinessDetailsFor(item.key)"
            :key="detail.label"
            class="readiness-card-detail-row"
          >
            <div>
              <span>{{ detail.label }}</span>
              <p v-if="detail.note">{{ detail.note }}</p>
            </div>
            <AppStatusPill :label="detail.value" :tone="detail.tone" />
          </div>
        </div>
      </article>
    </div>

    <div
      v-if="healthState.error.value || readinessState.error.value || setupState.error.value"
      class="alert-panel alert-panel--danger"
    >
      <strong>Readiness request failed</strong>
      <span>
        {{
          setupState.error.value?.message ??
          readinessState.error.value?.message ??
          healthState.error.value?.message
        }}
      </span>
    </div>

    <section class="glass-panel setup-progress-panel">
      <div class="section-heading">
        <h2>Setup progress</h2>
        <AppStatusPill
          :label="setup?.readiness.full_workflow_ready ? 'Complete' : 'In progress'"
          :tone="setup?.readiness.full_workflow_ready ? 'success' : 'warning'"
        />
      </div>
      <div class="setup-progress-strip" aria-label="Setup progress">
        <div
          v-for="(item, index) in setupProgressItems"
          :key="item.label"
          class="setup-progress-step"
          :class="`setup-progress-step--${item.tone}`"
        >
          <span class="setup-progress-index">{{ String(index + 1).padStart(2, '0') }}</span>
          <span class="state-dot" :class="`state-dot--${item.tone}`" />
          <div>
            <strong>{{ item.label }}</strong>
            <span>{{ item.value }}</span>
          </div>
        </div>
      </div>
    </section>

    <article class="glass-panel setup-panel setup-connection-panel">
      <div class="section-heading setup-connection-heading">
        <div class="section-title-block">
          <h2>Code Repository Connection</h2>
          <p>Connect the GitHub repository used for code-aware incident analysis.</p>
        </div>
        <AppStatusPill
          :label="`${githubConnections.length} configured`"
          :tone="githubConnections.length > 0 ? 'success' : 'warning'"
        />
      </div>

      <form class="connection-form" @submit.prevent="createGitHubConnection">
        <label class="form-field">
          <span>Name</span>
          <input
            v-model="githubName"
            type="text"
            autocomplete="off"
            placeholder="Demo order service"
            :aria-invalid="Boolean(shouldShowGitHubValidation && githubValidationErrors.name)"
          />
          <small v-if="shouldShowGitHubValidation && githubValidationErrors.name" class="form-error">
            {{ githubValidationErrors.name }}
          </small>
        </label>
        <label class="form-field">
          <span>Owner</span>
          <input
            v-model="githubOwner"
            type="text"
            autocomplete="off"
            placeholder="github-org"
            :aria-invalid="Boolean(shouldShowGitHubValidation && githubValidationErrors.owner)"
          />
          <small v-if="shouldShowGitHubValidation && githubValidationErrors.owner" class="form-error">
            {{ githubValidationErrors.owner }}
          </small>
        </label>
        <label class="form-field">
          <span>Repository</span>
          <input
            v-model="githubRepo"
            type="text"
            autocomplete="off"
            placeholder="repo-name"
            :aria-invalid="Boolean(shouldShowGitHubValidation && githubValidationErrors.repo)"
          />
          <small v-if="shouldShowGitHubValidation && githubValidationErrors.repo" class="form-error">
            {{ githubValidationErrors.repo }}
          </small>
        </label>
        <label class="form-field">
          <span>Branch</span>
          <input
            v-model="githubDefaultBranch"
            type="text"
            autocomplete="off"
            placeholder="main"
            :aria-invalid="Boolean(shouldShowGitHubValidation && githubValidationErrors.branch)"
          />
          <small v-if="shouldShowGitHubValidation && githubValidationErrors.branch" class="form-error">
            {{ githubValidationErrors.branch }}
          </small>
        </label>
        <button
          class="button-primary connection-submit"
          type="submit"
          :disabled="!canCreateGitHubConnection"s
        >
          {{ isCreatingGitHub ? 'Saving' : 'Save repository' }}
        </button>
      </form>

      <div v-if="createGitHubState.error.value" class="inline-error">
        {{ createGitHubState.error.value.message }}
      </div>

      <div class="connection-list" aria-label="GitHub connections">
        <div v-if="githubConnectionsState.isPending.value" class="empty-state-row">
          Loading repository connections
        </div>
        <div v-else-if="githubConnectionsState.error.value" class="empty-state-row">
          {{ githubConnectionsState.error.value.message }}
        </div>
        <div v-else-if="githubConnections.length === 0" class="empty-state-row">
          No code repository connections yet.
        </div>
        <template v-else>
          <div
            v-for="connection in githubConnections"
            :key="connection.id"
            class="connection-row"
          >
            <div>
              <strong>{{ connection.owner }}/{{ connection.repo }}</strong>
              <span>{{ connection.name }}</span>
            </div>
            <div>
              <span>Branch</span>
              <strong>{{ connection.default_branch }}</strong>
            </div>
            <div>
              <span>Status</span>
              <strong>{{ connection.connection_status }}</strong>
            </div>
            <div>
              <span>Updated</span>
              <strong>{{ formatConnectionDate(connection.updated_at) }}</strong>
            </div>
          </div>
        </template>
      </div>
    </article>

    <article class="glass-panel setup-panel setup-connection-panel">
      <div class="section-heading setup-connection-heading">
        <div class="section-title-block">
          <h2>Log Connection</h2>
          <p>Only Loki-compatible log sources are supported currently.</p>
        </div>
        <AppStatusPill
          :label="`${lokiConnections.length} configured`"
          :tone="lokiConnections.length > 0 ? 'success' : 'warning'"
        />
      </div>

      <form class="connection-form connection-form--loki" @submit.prevent="createLokiConnection">
        <label class="form-field">
          <span>Name</span>
          <input
            v-model="lokiName"
            type="text"
            autocomplete="off"
            placeholder="Grafana Cloud Loki"
            :aria-invalid="Boolean(shouldShowLokiValidation && lokiValidationErrors.name)"
          />
          <small v-if="shouldShowLokiValidation && lokiValidationErrors.name" class="form-error">
            {{ lokiValidationErrors.name }}
          </small>
        </label>
        <label class="form-field">
          <span>Base URL</span>
          <input
            v-model="lokiBaseUrl"
            type="url"
            autocomplete="off"
            placeholder="https://logs-prod.example.grafana.net"
            :aria-invalid="Boolean(shouldShowLokiValidation && lokiValidationErrors.baseUrl)"
          />
          <small v-if="shouldShowLokiValidation && lokiValidationErrors.baseUrl" class="form-error">
            {{ lokiValidationErrors.baseUrl }}
          </small>
        </label>
        <label class="form-field">
          <span>Environment</span>
          <input
            v-model="lokiEnvironment"
            type="text"
            autocomplete="off"
            placeholder="development"
            :aria-invalid="Boolean(shouldShowLokiValidation && lokiValidationErrors.environment)"
          />
          <small v-if="shouldShowLokiValidation && lokiValidationErrors.environment" class="form-error">
            {{ lokiValidationErrors.environment }}
          </small>
        </label>
        <div class="form-field form-field--query form-field--has-popover">
          <div class="form-label-row">
            <label for="loki-default-query">Default LogQL query</label>
            <button
              class="form-info-button"
              type="button"
              aria-label="Show default LogQL query guidance"
              :aria-expanded="showLokiQueryHelp"
              aria-controls="loki-query-help"
              @click="showLokiQueryHelp = !showLokiQueryHelp"
            >
              i
            </button>
          </div>
          <textarea
            id="loki-default-query"
            class="logql-query-input"
            v-model="lokiDefaultQuery"
            rows="2"
            autocomplete="off"
            placeholder="e.g. {service=&quot;demo-service&quot;, environment=&quot;local&quot;}"
            :aria-invalid="Boolean(shouldShowLokiValidation && lokiValidationErrors.query)"
          />
          <div
            v-if="showLokiQueryHelp"
            id="loki-query-help"
            class="form-info-popover"
            role="dialog"
            aria-label="Default LogQL query guidance"
          >
            Check the labels attached to your Loki streams, especially the service and
            environment labels. For service name x and environment y, use a selector like
            <code>{service=&quot;x&quot;, environment=&quot;y&quot;}</code>.
          </div>
          <small v-if="shouldShowLokiValidation && lokiValidationErrors.query" class="form-error">
            {{ lokiValidationErrors.query }}
          </small>
        </div>
        <label class="form-field">
          <span>Scan mode</span>
          <select v-model="lokiDefaultDetectionMode">
            <option
              v-for="option in lokiDetectionModeOptions"
              :key="option.value"
              :value="option.value"
            >
              {{ option.label }}
            </option>
          </select>
          <small class="form-helper">{{ selectedLokiDetectionMode.description }}</small>
        </label>
        <button
          class="button-primary connection-submit"
          type="submit"
          :disabled="!canCreateLokiConnection"
        >
          {{ isCreatingLoki ? 'Saving' : 'Save log connection' }}
        </button>
      </form>

      <div v-if="createLokiState.error.value" class="inline-error">
        {{ createLokiState.error.value.message }}
      </div>

      <div class="connection-list" aria-label="Loki connections">
        <div v-if="lokiConnectionsState.isPending.value" class="empty-state-row">
          Loading log connections
        </div>
        <div v-else-if="lokiConnectionsState.error.value" class="empty-state-row">
          {{ lokiConnectionsState.error.value.message }}
        </div>
        <div v-else-if="lokiConnections.length === 0" class="empty-state-row">
          No log connections yet.
        </div>
        <template v-else>
          <template
            v-for="connection in lokiConnections"
            :key="connection.id"
          >
            <div class="connection-row connection-row--loki">
            <div>
              <strong>{{ connection.name }}</strong>
              <span>{{ connection.base_url }}</span>
            </div>
            <div>
              <span>Default Query</span>
              <code class="connection-query">{{ connection.default_query }}</code>
            </div>
            <div>
              <span>Scan Mode</span>
              <strong>{{ lokiDetectionModeLabel(connection.default_detection_mode) }}</strong>
            </div>
            <div>
              <span>Status</span>
              <strong>{{ connection.connection_status }}</strong>
            </div>
            <div>
              <span>Updated</span>
              <strong>{{ formatConnectionDate(connection.updated_at) }}</strong>
            </div>
            <div class="connection-actions">
              <button
                class="button-secondary button-compact"
                type="button"
                :disabled="isUpdatingLoki"
                @click="startEditLokiDefaults(connection)"
              >
                Edit
              </button>
            </div>
            </div>

            <form
              v-if="editingLokiConnectionId === connection.id"
              class="connection-edit-form"
              @submit.prevent="saveLokiDefaults"
            >
              <label class="form-field form-field--query">
                <span>Default Query</span>
                <textarea
                  v-model="editLokiDefaultQuery"
                  class="logql-query-input"
                  rows="2"
                  autocomplete="off"
                  placeholder="e.g. {service=&quot;demo-service&quot;, environment=&quot;local&quot;}"
                  :aria-invalid="Boolean(lokiEditValidationErrors.query)"
                />
                <small v-if="lokiEditValidationErrors.query" class="form-error">
                  {{ lokiEditValidationErrors.query }}
                </small>
              </label>
              <label class="form-field">
                <span>Scan Mode</span>
                <select v-model="editLokiDefaultDetectionMode">
                  <option
                    v-for="option in lokiDetectionModeOptions"
                    :key="option.value"
                    :value="option.value"
                  >
                    {{ option.label }}
                  </option>
                </select>
                <small class="form-helper">
                  {{ lokiDetectionModeOptions.find((option) => option.value === editLokiDefaultDetectionMode)?.description }}
                </small>
              </label>
              <div class="connection-edit-actions">
                <button
                  class="button-primary button-compact"
                  type="submit"
                  :disabled="!canUpdateLokiDefaults"
                >
                  {{ isUpdatingLoki ? 'Saving' : 'Save' }}
                </button>
                <button
                  class="button-secondary button-compact"
                  type="button"
                  :disabled="isUpdatingLoki"
                  @click="cancelEditLokiDefaults"
                >
                  Cancel
                </button>
              </div>
              <div v-if="updateLokiState.error.value" class="inline-error connection-edit-error">
                {{ updateLokiState.error.value.message }}
              </div>
            </form>
          </template>
        </template>
      </div>
    </article>

  </section>
</template>
