<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type {
  LokiDetectionMode,
  LokiIncidentDetectionResponse,
  SetupStatusResponse
} from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

type DetectionResultGroup = {
  title: string
  empty: string
  values: string[]
  tone: StatusTone
}

const backend = useBackendApi()
const setupState = useClientAsyncState<SetupStatusResponse>()
const detectionState = useClientAsyncState<LokiIncidentDetectionResponse>()

const query = ref('')
const lookbackMinutes = ref(15)
const limit = ref(100)
const detectionMode = ref<LokiDetectionMode>('query_plus_heuristics')

const setup = computed(() => setupState.data.value)
const lokiConnection = computed(() => setup.value?.loki ?? null)
const repository = computed(() => setup.value?.repository ?? null)

const timeWindow = computed(() => {
  const end = new Date()
  const start = new Date(end.getTime() - lookbackMinutes.value * 60_000)
  return {
    startIso: start.toISOString(),
    endIso: end.toISOString()
  }
})

const canRunDetection = computed(
  () =>
    Boolean(lokiConnection.value?.id) &&
    query.value.trim().length > 0 &&
    lookbackMinutes.value > 0 &&
    limit.value > 0 &&
    !setupState.isPending.value &&
    !detectionState.isPending.value
)

const pageTone = computed<StatusTone>(() => {
  if (setupState.isError.value || detectionState.isError.value) {
    return 'danger'
  }
  if (detectionState.data.value) {
    return 'success'
  }
  return lokiConnection.value ? 'warning' : 'neutral'
})

const pageStatusLabel = computed(() => {
  if (setupState.isPending.value) {
    return 'Loading setup'
  }
  if (detectionState.isPending.value) {
    return 'Running detection'
  }
  if (!lokiConnection.value) {
    return 'No Loki source'
  }
  return detectionState.data.value ? 'Detection complete' : 'Manual bounded run'
})

const detectionWindowLabel = computed(
  () => `${formatDateTime(timeWindow.value.startIso)} -> ${formatDateTime(timeWindow.value.endIso)}`
)

const connectionItems = computed(() => [
  {
    label: 'Loki source',
    value: lokiConnection.value?.name ?? 'Not configured',
    tone: lokiConnection.value ? 'success' : 'warning'
  },
  {
    label: 'Environment',
    value: lokiConnection.value?.environment ?? 'Unknown',
    tone: lokiConnection.value ? 'success' : 'warning'
  },
  {
    label: 'Repository context',
    value: repository.value ? `${repository.value.owner}/${repository.value.repo}` : 'Optional context missing',
    tone: repository.value ? 'success' : 'warning'
  },
  {
    label: 'Detection mode',
    value: detectionMode.value,
    tone: 'neutral'
  }
])

const lastRunItems = computed(() => {
  const result = detectionState.data.value
  return [
    ['Matched logs', String(result?.matched_log_count ?? 0)],
    ['Fingerprints', String(result?.fingerprint_count ?? 0)],
    ['Created incidents', String(result?.created_incident_ids.length ?? 0)],
    ['Updated incidents', String(result?.updated_incident_ids.length ?? 0)],
    ['Analysis jobs', String(result?.analysis_job_ids.length ?? 0)]
  ]
})

const resultStateLabel = computed(() => {
  const result = detectionState.data.value
  if (!result) {
    return 'Run detection to capture Loki results.'
  }
  if (result.matched_log_count === 0) {
    return 'No matching logs were returned for this bounded window.'
  }
  if (result.created_incident_ids.length > 0) {
    return 'New incidents were created and analysis jobs were queued.'
  }
  if (result.updated_incident_ids.length > 0) {
    return 'Existing incidents were updated by deduplication.'
  }
  return 'Logs matched, but no incident records changed.'
})

const resultStateTone = computed<StatusTone>(() => {
  const result = detectionState.data.value
  if (!result) {
    return 'neutral'
  }
  if (result.matched_log_count === 0) {
    return 'warning'
  }
  if (result.created_incident_ids.length > 0 || result.updated_incident_ids.length > 0) {
    return 'success'
  }
  return 'warning'
})

const detectionResultGroups = computed<DetectionResultGroup[]>(() => {
  const result = detectionState.data.value
  return [
    {
      title: 'Created incidents',
      empty: 'No new incidents created.',
      values: result?.created_incident_ids ?? [],
      tone: 'success'
    },
    {
      title: 'Updated incidents',
      empty: 'No existing incidents updated.',
      values: result?.updated_incident_ids ?? [],
      tone: 'warning'
    },
    {
      title: 'Queued analysis jobs',
      empty: 'No analysis jobs queued.',
      values: result?.analysis_job_ids ?? [],
      tone: 'neutral'
    }
  ]
})
const detectionStateItems = computed(() => {
  const result = detectionState.data.value
  return [
    {
      label: 'Queued',
      value: result?.analysis_job_ids.length ? `${result.analysis_job_ids.length} jobs` : 'No jobs',
      tone: result?.analysis_job_ids.length ? 'warning' : 'neutral'
    },
    {
      label: 'Running',
      value: detectionState.isPending.value ? 'Active' : 'Idle',
      tone: detectionState.isPending.value ? 'warning' : 'neutral'
    },
    {
      label: 'Failed',
      value: detectionState.isError.value ? 'Needs review' : 'Clear',
      tone: detectionState.isError.value ? 'danger' : 'neutral'
    },
    {
      label: 'Completed',
      value: result ? 'Result captured' : 'No run',
      tone: result ? resultStateTone.value : 'neutral'
    }
  ]
})

async function refreshSetup() {
  const loaded = await setupState.execute(() => backend.getSetupStatus())
  if (loaded?.loki?.default_query && query.value.trim().length === 0) {
    query.value = loaded.loki.default_query
  }
}

async function runDetection() {
  const logConnectionId = lokiConnection.value?.id
  if (!logConnectionId || !canRunDetection.value) {
    return
  }

  await detectionState.execute(() =>
    backend.detectLokiIncidents({
      log_connection_id: logConnectionId,
      repository_connection_id: repository.value?.id ?? null,
      query: query.value.trim(),
      start: timeWindow.value.startIso,
      end: timeWindow.value.endIso,
      limit: limit.value,
      detection_mode: detectionMode.value
    })
  )
}

function formatDateTime(value: string): string {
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
        <p class="eyebrow">Detection</p>
        <h1>Loki incident trigger</h1>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
        <button
          class="button-secondary"
          type="button"
          :disabled="setupState.isPending.value"
          @click="refreshSetup"
        >
          Refresh setup
        </button>
      </div>
    </header>

    <div
      v-if="setupState.error.value || detectionState.error.value"
      class="alert-panel alert-panel--danger"
    >
      <strong>Detection request failed</strong>
      <span>{{ detectionState.error.value?.message ?? setupState.error.value?.message }}</span>
    </div>

    <div class="workflow-state-strip">
      <div
        v-for="item in detectionStateItems"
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

    <div class="dashboard-grid dashboard-grid--three">
      <article class="data-card">
        <p class="metric-label">Log source</p>
        <p class="metric-value">{{ lokiConnection?.name ?? 'Missing' }}</p>
        <p class="metric-note">{{ lokiConnection?.base_url ?? 'Create a Loki source in Setup' }}</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Window</p>
        <p class="metric-value">{{ lookbackMinutes }}m</p>
        <p class="metric-note">{{ detectionWindowLabel }}</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Mode</p>
        <p class="metric-value">{{ detectionMode }}</p>
        <p class="metric-note">Manual local run; workers remain terminal-driven</p>
      </article>
    </div>

    <article class="glass-panel">
      <div class="section-heading">
        <h2>Manual bounded detection</h2>
        <AppStatusPill label="Analysis queues after match" tone="warning" />
      </div>

      <form class="detection-form" @submit.prevent="runDetection">
        <label class="form-field form-field--query">
          <span>LogQL query</span>
          <textarea
            v-model="query"
            rows="3"
            autocomplete="off"
            placeholder="{service_name=&quot;demo-order-service&quot;} |= &quot;ERROR&quot;"
          />
        </label>

        <div class="detection-controls">
          <label class="form-field">
            <span>Lookback minutes</span>
            <input v-model.number="lookbackMinutes" type="number" min="1" max="1440" />
          </label>
          <label class="form-field">
            <span>Limit</span>
            <input v-model.number="limit" type="number" min="1" max="5000" />
          </label>
          <label class="form-field">
            <span>Detection mode</span>
            <select v-model="detectionMode">
              <option value="query_plus_heuristics">query_plus_heuristics</option>
              <option value="query_only">query_only</option>
            </select>
          </label>
          <button
            class="button-primary detection-submit"
            type="submit"
            :disabled="!canRunDetection"
          >
            {{ detectionState.isPending.value ? 'Running' : 'Run detection' }}
          </button>
        </div>
      </form>

      <div v-if="!setupState.isPending.value && !lokiConnection" class="empty-state-row state-empty-row">
        Configure a Loki source before running detection.
      </div>
    </article>

    <div class="setup-grid">
      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Detection context</h2>
          <AppStatusPill
            :label="lokiConnection ? 'Ready to query' : 'Missing source'"
            :tone="lokiConnection ? 'success' : 'warning'"
          />
        </div>
        <div class="readiness-list">
          <div v-for="item in connectionItems" :key="item.label" class="readiness-row">
            <span class="state-dot" :class="`state-dot--${item.tone}`" />
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
          </div>
        </div>
      </article>

      <article class="glass-panel setup-panel">
        <div class="section-heading">
          <h2>Last manual run</h2>
          <AppStatusPill
            :label="detectionState.data.value ? 'Result captured' : 'No run yet'"
            :tone="detectionState.data.value ? 'success' : 'neutral'"
          />
        </div>
        <div class="mode-grid">
          <div v-for="[label, value] in lastRunItems" :key="label" class="mode-tile">
            <span>{{ label }}</span>
            <strong>{{ value }}</strong>
          </div>
        </div>
      </article>
    </div>

    <article class="glass-panel">
      <div class="section-heading">
        <h2>Detection results</h2>
        <AppStatusPill :label="resultStateLabel" :tone="resultStateTone" />
      </div>

      <div class="detection-result-summary">
        <div class="result-stat">
          <span>Matched logs</span>
          <strong>{{ detectionState.data.value?.matched_log_count ?? 0 }}</strong>
        </div>
        <div class="result-stat">
          <span>Fingerprints</span>
          <strong>{{ detectionState.data.value?.fingerprint_count ?? 0 }}</strong>
        </div>
        <div class="result-stat">
          <span>Incident changes</span>
          <strong>
            {{
              (detectionState.data.value?.created_incident_ids.length ?? 0) +
              (detectionState.data.value?.updated_incident_ids.length ?? 0)
            }}
          </strong>
        </div>
        <div class="result-stat">
          <span>Analysis jobs</span>
          <strong>{{ detectionState.data.value?.analysis_job_ids.length ?? 0 }}</strong>
        </div>
      </div>

      <div v-if="!detectionState.data.value" class="empty-state-row detection-empty-state">
        Run a bounded Loki detection to inspect created incidents, deduplicated updates, and queued analysis jobs.
      </div>

      <div v-else class="detection-result-groups">
        <section
          v-for="group in detectionResultGroups"
          :key="group.title"
          class="result-group"
        >
          <div class="result-group-heading">
            <span>{{ group.title }}</span>
            <AppStatusPill
              :label="String(group.values.length)"
              :tone="group.values.length > 0 ? group.tone : 'neutral'"
            />
          </div>
          <div v-if="group.values.length === 0" class="result-empty">
            {{ group.empty }}
          </div>
          <div v-else class="result-id-list">
            <code v-for="value in group.values" :key="value" class="result-id-chip">
              {{ value }}
            </code>
          </div>
        </section>
      </div>
    </article>
  </section>
</template>
