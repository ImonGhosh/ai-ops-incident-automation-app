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

type DetectionModeOption = {
  value: LokiDetectionMode
  label: string
  description: string
}

const backend = useBackendApi()
const setupState = useClientAsyncState<SetupStatusResponse>()
const detectionState = useClientAsyncState<LokiIncidentDetectionResponse>()

const query = ref('')
const lookbackMinutes = ref(15)
const limit = ref(100)
const detectionMode = ref<LokiDetectionMode>('query_plus_heuristics')
const advancedQueryOpen = ref(false)

const detectionModeOptions: DetectionModeOption[] = [
  {
    value: 'query_plus_heuristics',
    label: 'Detect failures',
    description: 'Uses the current Log Query, internally filters only failure logs and queues analysis.'
  },
  {
    value: 'query_only',
    label: 'Use exact query',
    description: 'Uses the current Log Query, treats every matching log as incident evidence and queues analysis.'
  }
]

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
  return detectionState.data.value ? 'Detection complete' : 'Ready to scan'
})

const detectionWindowLabel = computed(
  () => `${formatDateTime(timeWindow.value.startIso)} -> ${formatDateTime(timeWindow.value.endIso)}`
)

const selectedDetectionMode = computed(
  () =>
    detectionModeOptions.find((option) => option.value === detectionMode.value) ??
    detectionModeOptions[0]
)

const scanScopeLabel = computed(() => {
  const trimmedQuery = query.value.trim()
  return trimmedQuery.length > 0 ? trimmedQuery : 'No Log Query'
})

const resultStateLabel = computed(() => {
  const result = detectionState.data.value
  if (!result) {
    return 'No scan yet'
  }
  if (result.matched_log_count === 0) {
    return 'No matching logs'
  }
  if (result.created_incident_ids.length > 0) {
    return 'Incidents detected'
  }
  if (result.updated_incident_ids.length > 0) {
    return 'Existing incidents updated'
  }
  return 'Logs matched'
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
    }
  ]
})

async function refreshSetup() {
  const loaded = await setupState.execute(() => backend.getSetupStatus())
  if (loaded?.loki?.default_query && query.value.trim().length === 0) {
    query.value = loaded.loki.default_query
  }
  if (loaded?.loki?.default_detection_mode) {
    detectionMode.value = loaded.loki.default_detection_mode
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
        <h1>Detect Incidents</h1>
        <p class="page-intro">
          Scan the configured Loki source for failure signals and queue incident analysis.
        </p>
      </div>
      <div class="page-actions">
        <AppStatusPill
          v-if="pageStatusLabel !== 'Ready to scan'"
          :label="pageStatusLabel"
          :tone="pageTone"
        />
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

    <div class="dashboard-grid dashboard-grid--three">
      <article class="data-card detection-status-card">
        <p class="metric-label">Log source</p>
        <p class="metric-value detection-card-value">{{ lokiConnection?.name ?? 'Missing' }}</p>
        <p class="metric-note">
          {{
            lokiConnection
              ? `${lokiConnection.environment} - ${lokiConnection.base_url}`
              : 'Create a Loki source in Setup.'
          }}
        </p>
      </article>
      <article class="data-card detection-status-card">
        <p class="metric-label">Window</p>
        <p class="metric-value detection-card-value">{{ lookbackMinutes }}m</p>
        <p class="metric-note">{{ detectionWindowLabel }}</p>
      </article>
      <article class="data-card detection-status-card">
        <p class="metric-label">Scan type</p>
        <p class="metric-value detection-card-value">{{ selectedDetectionMode.label }}</p>
        <p class="metric-note">{{ selectedDetectionMode.description }}</p>
      </article>
    </div>

    <article class="glass-panel detection-run-panel">
      <div class="section-heading">
        <h2>Manual bounded detection</h2>
      </div>

      <form class="detection-form" @submit.prevent="runDetection">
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
            <span>Scan type</span>
            <select v-model="detectionMode">
              <option
                v-for="option in detectionModeOptions"
                :key="option.value"
                :value="option.value"
              >
                {{ option.label }}
              </option>
            </select>
            <small class="form-helper">{{ selectedDetectionMode.description }}</small>
          </label>
          <button
            class="button-primary detection-submit"
            type="submit"
            :disabled="!canRunDetection"
          >
            {{ detectionState.isPending.value ? 'Running' : 'Run detection' }}
          </button>
        </div>

        <section class="detection-query-summary">
          <div>
            <span>Log Query</span>
            <code>{{ scanScopeLabel }}</code>
          </div>
          <button
            class="button-secondary"
            type="button"
            @click="advancedQueryOpen = !advancedQueryOpen"
          >
            {{ advancedQueryOpen ? 'Hide advanced query' : 'Advanced query' }}
          </button>
        </section>

        <section v-if="advancedQueryOpen" class="detection-advanced-query">
          <label class="form-field form-field--query">
            <span>Edit Query</span>
            <textarea
              v-model="query"
              rows="3"
              autocomplete="off"
              placeholder="{service_name=&quot;demo-order-service&quot;} |= &quot;ERROR&quot;"
            />
          </label>
        </section>
      </form>

      <div v-if="!setupState.isPending.value && !lokiConnection" class="empty-state-row state-empty-row">
        Configure a Loki source before running detection.
      </div>

      <section class="detection-results-section">
        <div class="section-heading">
          <div class="section-title-block">
            <h2>Detection results</h2>
            <p>Review matched logs, detected incidents, existing incident updates, and queued analysis.</p>
          </div>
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
            <span>Incidents detected</span>
            <strong>
              {{
                (detectionState.data.value?.created_incident_ids.length ?? 0) +
                (detectionState.data.value?.updated_incident_ids.length ?? 0)
              }}
            </strong>
          </div>
          <div class="result-stat">
            <span>Analysis queued</span>
            <strong>{{ detectionState.data.value?.analysis_job_ids.length ?? 0 }}</strong>
          </div>
        </div>

        <div v-if="!detectionState.data.value" class="empty-state-row detection-empty-state">
          Run detection to see matching logs, detected incidents, existing incident updates, and analysis jobs.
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
          <section class="result-group">
            <div class="result-group-heading">
              <span>Analysis jobs</span>
              <AppStatusPill
                :label="String(detectionState.data.value.analysis_job_ids.length)"
                :tone="detectionState.data.value.analysis_job_ids.length > 0 ? 'warning' : 'neutral'"
              />
            </div>
            <div v-if="detectionState.data.value.analysis_job_ids.length === 0" class="result-empty">
              No analysis jobs queued.
            </div>
            <div v-else class="result-id-list">
              <code
                v-for="value in detectionState.data.value.analysis_job_ids"
                :key="value"
                class="result-id-chip"
              >
                {{ value }}
              </code>
            </div>
          </section>
        </div>
      </section>
    </article>
  </section>
</template>
