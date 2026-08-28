<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type {
  GitHubConnectionResponse,
  HealthResponse,
  LokiConnectionResponse,
  ReadinessResponse,
  SetupStatusResponse
} from '~/types/api'

type ReadinessTone = 'neutral' | 'success' | 'warning' | 'danger'

type ReadinessItem = {
  label: string
  value: string
  tone: ReadinessTone
}

const backend = useBackendApi()
const healthState = useClientAsyncState<HealthResponse>()
const readinessState = useClientAsyncState<ReadinessResponse>()
const setupState = useClientAsyncState<SetupStatusResponse>()
const githubConnectionsState = useClientAsyncState<GitHubConnectionResponse[]>()
const createGitHubState = useClientAsyncState<GitHubConnectionResponse>()
const lokiConnectionsState = useClientAsyncState<LokiConnectionResponse[]>()
const createLokiState = useClientAsyncState<LokiConnectionResponse>()

const githubName = ref('')
const githubOwner = ref('')
const githubRepo = ref('')
const githubDefaultBranch = ref('main')
const lokiName = ref('')
const lokiBaseUrl = ref('')
const lokiDefaultQuery = ref('{service_name="demo-order-service"}')
const lokiEnvironment = ref('development')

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

const canCreateGitHubConnection = computed(
  () =>
    githubName.value.trim().length > 0 &&
    githubOwner.value.trim().length > 0 &&
    githubRepo.value.trim().length > 0 &&
    !isCreatingGitHub.value
)

const canCreateLokiConnection = computed(
  () =>
    lokiName.value.trim().length > 0 &&
    lokiBaseUrl.value.trim().length > 0 &&
    lokiDefaultQuery.value.trim().length > 0 &&
    !isCreatingLoki.value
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

const readinessItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  return [
    {
      label: 'System',
      value: healthState.data.value?.status === 'ok' ? 'Reachable' : 'Unavailable',
      tone: healthState.data.value?.status === 'ok' ? 'success' : 'danger'
    },
    {
      label: 'Automation',
      value: current?.readiness.analysis_ready ? 'Ready' : 'Pending',
      tone: current?.readiness.analysis_ready ? 'success' : 'warning'
    },
    {
      label: 'Repository',
      value: current?.readiness.repository_configured ? 'Configured' : 'Missing',
      tone: current?.readiness.repository_configured ? 'success' : 'warning'
    },
    {
      label: 'Loki',
      value: current?.readiness.loki_configured ? 'Configured' : 'Missing',
      tone: current?.readiness.loki_configured ? 'success' : 'warning'
    },
    {
      label: 'Snapshot',
      value: current?.readiness.repository_synced ? 'Available' : 'Not synced',
      tone: current?.readiness.repository_synced ? 'success' : 'warning'
    },
    {
      label: 'Delivery',
      value: current?.readiness.delivery_ready ? 'Ready' : 'Not ready',
      tone: current?.readiness.delivery_ready ? 'success' : 'warning'
    }
  ]
})

const connectionItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  return [
    {
      label: 'GitHub connection',
      value: current?.repository
        ? `${current.repository.owner}/${current.repository.repo}`
        : 'Not configured',
      tone: current?.repository ? 'success' : 'warning'
    },
    {
      label: 'Repository sync',
      value: current?.latest_repo_sync_job?.status ?? 'Not started',
      tone: statusTone(current?.latest_repo_sync_job?.status)
    },
    {
      label: 'Repository snapshot',
      value: current?.latest_repository_snapshot ? 'Available' : 'Not available',
      tone: current?.latest_repository_snapshot ? 'success' : 'warning'
    },
    {
      label: 'Log source',
      value: current?.loki?.name ?? 'Not configured',
      tone: current?.loki ? 'success' : 'warning'
    },
    {
      label: 'Log access',
      value: current?.readiness.loki_credentials_configured ? 'Ready' : 'Pending',
      tone: current?.readiness.loki_credentials_configured ? 'success' : 'warning'
    }
  ]
})

const deliveryItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  return [
    {
      label: 'Slack',
      value: current?.slack.configured ? 'Configured' : 'Pending',
      tone: current?.slack.configured ? 'success' : 'warning'
    },
    {
      label: 'Ticket',
      value: current?.ticket.configured ? 'Configured' : 'Pending',
      tone: current?.ticket.configured ? 'success' : 'warning'
    }
  ]
})

const automationItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  return [
    {
      label: 'Repository context',
      value: current?.readiness.repository_synced ? 'Available' : 'Waiting',
      tone: current?.readiness.repository_synced ? 'success' : 'warning'
    },
    {
      label: 'Detection',
      value: current?.readiness.detection_ready ? 'Ready' : 'Pending',
      tone: current?.readiness.detection_ready ? 'success' : 'warning'
    },
    {
      label: 'Analysis',
      value: current?.readiness.analysis_ready ? 'Ready' : 'Pending',
      tone: current?.readiness.analysis_ready ? 'success' : 'warning'
    },
    {
      label: 'Delivery',
      value: current?.readiness.delivery_ready ? 'Ready' : 'Pending',
      tone: current?.readiness.delivery_ready ? 'success' : 'warning'
    }
  ]
})

const configurationItems = computed<ReadinessItem[]>(() => {
  const current = setup.value
  return [
    {
      label: 'Repositories',
      value: `${githubConnections.value.length} connected`,
      tone: githubConnections.value.length > 0 ? 'success' : 'warning'
    },
    {
      label: 'Log sources',
      value: `${lokiConnections.value.length} connected`,
      tone: lokiConnections.value.length > 0 ? 'success' : 'warning'
    },
    {
      label: 'Snapshot',
      value: current?.latest_repository_snapshot
        ? shortCommit(current.latest_repository_snapshot.commit_sha) ?? 'Available'
        : 'Not available',
      tone: current?.latest_repository_snapshot ? 'success' : 'warning'
    },
    {
      label: 'Latest update',
      value: updatedAt.value,
      tone: current ? 'neutral' : 'warning'
    }
  ]
})

const setupStateItems = computed(() => [
  {
    label: 'Loading',
    value: isRefreshing.value ? 'Active' : 'Idle',
    tone: isRefreshing.value ? 'warning' : 'neutral'
  },
  {
    label: 'Pending',
    value: setup.value?.readiness.full_workflow_ready ? 'Clear' : 'Open',
    tone: setup.value?.readiness.full_workflow_ready ? 'success' : 'warning'
  },
  {
    label: 'Failed',
    value: pageTone.value === 'danger' ? 'Needs review' : 'Clear',
    tone: pageTone.value === 'danger' ? 'danger' : 'neutral'
  },
  {
    label: 'Completed',
    value: setup.value?.readiness.full_workflow_ready ? 'Ready' : 'Not ready',
    tone: setup.value?.readiness.full_workflow_ready ? 'success' : 'neutral'
  }
])

const updatedAt = computed(() => {
  const timestamp =
    setup.value?.latest_repo_sync_job?.updated_at ??
    setup.value?.latest_repository_snapshot?.updated_at
  return timestamp ? formatDateTime(timestamp) : 'Awaiting status update'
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
      environment: lokiEnvironment.value.trim() || undefined
    })
  )

  if (!created) {
    return
  }

  lokiName.value = ''
  lokiBaseUrl.value = ''
  lokiDefaultQuery.value = created.default_query || '{service_name="demo-order-service"}'
  lokiEnvironment.value = created.environment || 'development'
  await refreshSetup()
}

function statusTone(status?: string | null): ReadinessTone {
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

function formatDateTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  }).format(new Date(value))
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
        <p class="eyebrow">Setup</p>
        <h1>Readiness control</h1>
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
        :key="item.label"
        class="data-card readiness-summary-card"
      >
        <div class="readiness-card-header">
          <span class="state-dot" :class="`state-dot--${item.tone}`" />
          <p class="metric-label">{{ item.label }}</p>
        </div>
        <p class="metric-value">{{ item.value }}</p>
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

    <div class="workflow-state-strip">
      <div
        v-for="item in setupStateItems"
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

    <article class="glass-panel setup-panel">
      <div class="section-heading">
        <h2>GitHub repository connections</h2>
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
          />
        </label>
        <label class="form-field">
          <span>Owner</span>
          <input
            v-model="githubOwner"
            type="text"
            autocomplete="off"
            placeholder="github-org"
          />
        </label>
        <label class="form-field">
          <span>Repository</span>
          <input
            v-model="githubRepo"
            type="text"
            autocomplete="off"
            placeholder="repo-name"
          />
        </label>
        <label class="form-field">
          <span>Branch</span>
          <input
            v-model="githubDefaultBranch"
            type="text"
            autocomplete="off"
            placeholder="main"
          />
        </label>
        <button
          class="button-primary connection-submit"
          type="submit"
          :disabled="!canCreateGitHubConnection"
        >
          {{ isCreatingGitHub ? 'Creating' : 'Create connection' }}
        </button>
      </form>

      <div v-if="createGitHubState.error.value" class="inline-error">
        {{ createGitHubState.error.value.message }}
      </div>

      <div class="connection-list" aria-label="GitHub connections">
        <div v-if="githubConnectionsState.isPending.value" class="empty-state-row">
          Loading GitHub connections
        </div>
        <div v-else-if="githubConnectionsState.error.value" class="empty-state-row">
          {{ githubConnectionsState.error.value.message }}
        </div>
        <div v-else-if="githubConnections.length === 0" class="empty-state-row">
          No GitHub repository connections yet.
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

    <article class="glass-panel setup-panel">
      <div class="section-heading">
        <h2>Loki log source connections</h2>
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
          />
        </label>
        <label class="form-field">
          <span>Base URL</span>
          <input
            v-model="lokiBaseUrl"
            type="url"
            autocomplete="off"
            placeholder="https://logs-prod.example.grafana.net"
          />
        </label>
        <label class="form-field">
          <span>Environment</span>
          <input
            v-model="lokiEnvironment"
            type="text"
            autocomplete="off"
            placeholder="development"
          />
        </label>
        <label class="form-field form-field--query">
          <span>Default LogQL query</span>
          <textarea
            v-model="lokiDefaultQuery"
            rows="2"
            autocomplete="off"
            placeholder="{service_name=&quot;demo-order-service&quot;}"
          />
        </label>
        <button
          class="button-primary connection-submit"
          type="submit"
          :disabled="!canCreateLokiConnection"
        >
          {{ isCreatingLoki ? 'Creating' : 'Create log source' }}
        </button>
      </form>

      <div v-if="createLokiState.error.value" class="inline-error">
        {{ createLokiState.error.value.message }}
      </div>

      <div class="connection-list" aria-label="Loki connections">
        <div v-if="lokiConnectionsState.isPending.value" class="empty-state-row">
          Loading Loki connections
        </div>
        <div v-else-if="lokiConnectionsState.error.value" class="empty-state-row">
          {{ lokiConnectionsState.error.value.message }}
        </div>
        <div v-else-if="lokiConnections.length === 0" class="empty-state-row">
          No Loki log source connections yet.
        </div>
        <template v-else>
          <div
            v-for="connection in lokiConnections"
            :key="connection.id"
            class="connection-row connection-row--loki"
          >
            <div>
              <strong>{{ connection.name }}</strong>
              <span>{{ connection.base_url }}</span>
            </div>
            <div>
              <span>Environment</span>
              <strong>{{ connection.environment }}</strong>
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

    <div class="setup-grid">
      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Workflow readiness</h2>
          <AppStatusPill
            :label="setup?.readiness.full_workflow_ready ? 'Complete' : 'Staged'"
            :tone="setup?.readiness.full_workflow_ready ? 'success' : 'warning'"
          />
        </div>
        <div class="readiness-list">
          <div
            v-for="item in connectionItems"
            :key="item.label"
            class="readiness-row"
          >
            <span class="state-dot" :class="`state-dot--${item.tone}`" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </article>

      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Automation readiness</h2>
          <AppStatusPill
            :label="setup?.readiness.analysis_ready ? 'Ready' : 'Pending'"
            :tone="setup?.readiness.analysis_ready ? 'success' : 'warning'"
          />
        </div>
        <div class="readiness-list">
          <div v-for="item in automationItems" :key="item.label" class="readiness-row">
            <span class="state-dot" :class="`state-dot--${item.tone}`" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </article>
    </div>

    <div class="setup-grid">
      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Delivery readiness</h2>
          <AppStatusPill
            :label="setup?.readiness.delivery_ready ? 'Ready' : 'Pending'"
            :tone="setup?.readiness.delivery_ready ? 'success' : 'warning'"
          />
        </div>
        <div class="readiness-list">
          <div v-for="item in deliveryItems" :key="item.label" class="readiness-row">
            <span class="state-dot" :class="`state-dot--${item.tone}`" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </article>

      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Configuration summary</h2>
          <AppStatusPill
            :label="setup?.readiness.full_workflow_ready ? 'Complete' : 'In progress'"
            :tone="setup?.readiness.full_workflow_ready ? 'success' : 'warning'"
          />
        </div>
        <div class="readiness-list">
          <div v-for="item in configurationItems" :key="item.label" class="readiness-row">
            <span class="state-dot" :class="`state-dot--${item.tone}`" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>
