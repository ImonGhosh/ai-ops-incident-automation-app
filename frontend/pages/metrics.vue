<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { IncidentResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

type DistributionRow = {
  label: string
  count: number
  percent: number
  tone: StatusTone
}

const backend = useBackendApi()
const incidentsState = useClientAsyncState<IncidentResponse[]>()

const statusFilter = ref('all')
const severityFilter = ref('all')
const serviceFilter = ref('all')
const environmentFilter = ref('all')
const deliveryFilter = ref('all')

const incidents = computed(() => incidentsState.data.value ?? [])
const filteredIncidents = computed(() =>
  incidents.value.filter((incident) => {
    return (
      matchesFilter(statusFilter.value, incident.status) &&
      matchesFilter(severityFilter.value, incident.severity) &&
      matchesFilter(serviceFilter.value, incident.service_name) &&
      matchesFilter(environmentFilter.value, incident.environment) &&
      matchesFilter(deliveryFilter.value, deliveryStatus(incident))
    )
  })
)

const statusOptions = computed(() => uniqueOptions(incidents.value.map((incident) => incident.status)))
const severityOptions = computed(() => uniqueOptions(incidents.value.map((incident) => incident.severity)))
const serviceOptions = computed(() => uniqueOptions(incidents.value.map((incident) => incident.service_name)))
const environmentOptions = computed(() =>
  uniqueOptions(incidents.value.map((incident) => incident.environment))
)
const deliveryOptions = computed(() =>
  uniqueOptions(incidents.value.map((incident) => deliveryStatus(incident)))
)

const visibleCount = computed(() => filteredIncidents.value.length)
const totalOccurrences = computed(() =>
  filteredIncidents.value.reduce((sum, incident) => sum + incident.occurrence_count, 0)
)
const analysisCompleted = computed(
  () =>
    filteredIncidents.value.filter((incident) =>
      ['analysis_completed', 'notified', 'completed'].includes(incident.status)
    ).length
)
const analysisFailed = computed(
  () => filteredIncidents.value.filter((incident) => incident.status === 'failed').length
)
const slackSent = computed(
  () =>
    filteredIncidents.value.filter(
      (incident) => incident.delivery_state?.slack?.status === 'sent'
    ).length
)
const ticketsCreated = computed(
  () =>
    filteredIncidents.value.filter(
      (incident) => incident.delivery_state?.ticket?.status === 'sent'
    ).length
)
const deliveryFailures = computed(() =>
  filteredIncidents.value.reduce((count, incident) => {
    const slackFailed = incident.delivery_state?.slack?.status === 'failed' ? 1 : 0
    const ticketFailed = incident.delivery_state?.ticket?.status === 'failed' ? 1 : 0
    return count + slackFailed + ticketFailed
  }, 0)
)

const severityRows = computed(() =>
  distributionRows(
    countBy(filteredIncidents.value, (incident) => incident.severity),
    visibleCount.value,
    severityTone
  )
)
const statusRows = computed(() =>
  distributionRows(
    countBy(filteredIncidents.value, (incident) => incident.status),
    visibleCount.value,
    statusTone
  )
)
const deliveryRows = computed(() =>
  distributionRows(
    countBy(filteredIncidents.value, (incident) => deliveryStatus(incident)),
    visibleCount.value,
    statusTone
  )
)
const deliveryChannelRows = computed(() => [
  {
    label: 'Slack sent',
    count: slackSent.value,
    percent: percentOf(slackSent.value, visibleCount.value),
    tone: 'success' as StatusTone
  },
  {
    label: 'Tickets created',
    count: ticketsCreated.value,
    percent: percentOf(ticketsCreated.value, visibleCount.value),
    tone: 'success' as StatusTone
  },
  {
    label: 'Delivery failures',
    count: deliveryFailures.value,
    percent: percentOf(deliveryFailures.value, Math.max(visibleCount.value * 2, 1)),
    tone: deliveryFailures.value > 0 ? 'danger' as StatusTone : 'neutral' as StatusTone
  }
])
const failedDeliveryIncidents = computed(() =>
  filteredIncidents.value.filter((incident) => {
    return (
      incident.delivery_state?.slack?.status === 'failed' ||
      incident.delivery_state?.ticket?.status === 'failed'
    )
  })
)
const metricStateItems = computed(() => [
  {
    label: 'Loading',
    value: incidentsState.isPending.value ? 'Active' : 'Idle',
    tone: incidentsState.isPending.value ? 'warning' : 'neutral'
  },
  {
    label: 'Empty',
    value: incidents.value.length === 0 && !incidentsState.isPending.value ? 'No data' : 'Clear',
    tone: incidents.value.length === 0 && !incidentsState.isPending.value ? 'warning' : 'neutral'
  },
  {
    label: 'Failed',
    value: incidentsState.isError.value ? 'Needs review' : 'Clear',
    tone: incidentsState.isError.value ? 'danger' : 'neutral'
  },
  {
    label: 'Completed',
    value: visibleCount.value > 0 ? 'Rendered' : 'Pending',
    tone: visibleCount.value > 0 ? 'success' : 'neutral'
  }
])

const pageTone = computed<StatusTone>(() => {
  if (incidentsState.isError.value) {
    return 'danger'
  }
  if (incidentsState.isPending.value) {
    return 'warning'
  }
  return incidents.value.length > 0 ? 'success' : 'neutral'
})
const pageStatusLabel = computed(() => {
  if (incidentsState.isPending.value) {
    return 'Loading metrics'
  }
  if (incidentsState.isError.value) {
    return 'Metrics unavailable'
  }
  return `${visibleCount.value} of ${incidents.value.length} incidents`
})

async function refreshMetrics() {
  await incidentsState.execute(() => backend.listIncidents())
}

function resetFilters() {
  statusFilter.value = 'all'
  severityFilter.value = 'all'
  serviceFilter.value = 'all'
  environmentFilter.value = 'all'
  deliveryFilter.value = 'all'
}

function matchesFilter(filter: string, value?: string | null): boolean {
  return filter === 'all' || value === filter
}

function uniqueOptions(values: Array<string | null | undefined>): string[] {
  return Array.from(new Set(values.filter((value): value is string => Boolean(value)))).sort()
}

function countBy<T>(items: T[], selector: (item: T) => string | null | undefined) {
  return items.reduce<Record<string, number>>((counts, item) => {
    const key = selector(item) || 'unknown'
    counts[key] = (counts[key] ?? 0) + 1
    return counts
  }, {})
}

function distributionRows(
  counts: Record<string, number>,
  total: number,
  toneResolver: (label?: string | null) => StatusTone
): DistributionRow[] {
  return Object.entries(counts)
    .map(([label, count]) => ({
      label,
      count,
      percent: percentOf(count, total),
      tone: toneResolver(label)
    }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
}

function percentOf(count: number, total: number): number {
  if (total <= 0) {
    return 0
  }
  return Math.round((count / total) * 100)
}

function deliveryStatus(incident: IncidentResponse): string {
  return incident.delivery_state?.overall_status ?? 'not_started'
}

function deliveryError(incident: IncidentResponse): string {
  return [
    incident.delivery_state?.slack?.error_message
      ? `Slack: ${incident.delivery_state.slack.error_message}`
      : null,
    incident.delivery_state?.ticket?.error_message
      ? `Ticket: ${incident.delivery_state.ticket.error_message}`
      : null
  ].filter(Boolean).join(' | ')
}

function statusTone(status?: string | null): StatusTone {
  if (!status || status === 'not_started') {
    return 'neutral'
  }
  if (['completed', 'analysis_completed', 'notified', 'sent'].includes(status)) {
    return 'success'
  }
  if (['failed', 'cancelled'].includes(status)) {
    return 'danger'
  }
  return 'warning'
}

function severityTone(severity?: string | null): StatusTone {
  if (severity === 'critical' || severity === 'high') {
    return 'danger'
  }
  if (severity === 'medium') {
    return 'warning'
  }
  if (severity === 'low') {
    return 'success'
  }
  return 'neutral'
}

onMounted(() => {
  void refreshMetrics()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <p class="eyebrow">Metrics</p>
        <h1>Operational pulse</h1>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
        <button
          class="button-secondary"
          type="button"
          :disabled="incidentsState.isPending.value"
          @click="refreshMetrics"
        >
          Refresh
        </button>
      </div>
    </header>

    <div v-if="incidentsState.error.value" class="alert-panel alert-panel--danger">
      <strong>Metrics request failed</strong>
      <span>{{ incidentsState.error.value.message }}</span>
    </div>

    <div class="workflow-state-strip">
      <div
        v-for="item in metricStateItems"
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

    <div class="glass-panel">
      <div class="section-heading">
        <h2>Metric filters</h2>
        <button class="button-secondary" type="button" @click="resetFilters">
          Reset
        </button>
      </div>

      <div class="incident-filter-bar" aria-label="Metric filters">
        <label class="form-field">
          <span>Status</span>
          <select v-model="statusFilter">
            <option value="all">All statuses</option>
            <option v-for="option in statusOptions" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="form-field">
          <span>Severity</span>
          <select v-model="severityFilter">
            <option value="all">All severities</option>
            <option v-for="option in severityOptions" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="form-field">
          <span>Service</span>
          <select v-model="serviceFilter">
            <option value="all">All services</option>
            <option v-for="option in serviceOptions" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="form-field">
          <span>Environment</span>
          <select v-model="environmentFilter">
            <option value="all">All environments</option>
            <option v-for="option in environmentOptions" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
        <label class="form-field">
          <span>Delivery</span>
          <select v-model="deliveryFilter">
            <option value="all">All delivery states</option>
            <option v-for="option in deliveryOptions" :key="option" :value="option">
              {{ option }}
            </option>
          </select>
        </label>
      </div>
    </div>

    <div class="dashboard-grid dashboard-grid--six">
      <article class="data-card">
        <p class="metric-label">Detected</p>
        <p class="metric-value">{{ visibleCount }}</p>
        <p class="metric-note">{{ incidents.length }} total incidents</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Occurrences</p>
        <p class="metric-value">{{ totalOccurrences }}</p>
        <p class="metric-note">Filtered event volume</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Analysis OK</p>
        <p class="metric-value">{{ analysisCompleted }}</p>
        <p class="metric-note">Completed incidents</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Analysis failed</p>
        <p class="metric-value">{{ analysisFailed }}</p>
        <p class="metric-note">Failed incidents</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Slack</p>
        <p class="metric-value">{{ slackSent }}</p>
        <p class="metric-note">Notifications sent</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Tickets</p>
        <p class="metric-value">{{ ticketsCreated }}</p>
        <p class="metric-note">Created tickets</p>
      </article>
    </div>

    <div v-if="incidentsState.isPending.value && incidents.length === 0" class="glass-panel">
      <div class="empty-state-row">Loading incident metrics.</div>
    </div>
    <div v-else-if="incidents.length === 0" class="glass-panel">
      <div class="empty-state-row">No incident metrics are available yet.</div>
    </div>
    <div v-else-if="filteredIncidents.length === 0" class="glass-panel">
      <div class="empty-state-row">No metrics match the selected filters.</div>
    </div>

    <div v-else class="metrics-chart-grid">
      <article class="glass-panel metric-chart-panel">
        <div class="section-heading">
          <h2>Severity distribution</h2>
          <AppStatusPill :label="`${visibleCount} incidents`" tone="neutral" />
        </div>
        <div class="metric-bar-list">
          <div v-for="row in severityRows" :key="row.label" class="metric-bar-row">
            <div class="metric-bar-meta">
              <span>{{ row.label }}</span>
              <strong>{{ row.count }}</strong>
            </div>
            <div class="metric-bar-track">
              <span
                class="metric-bar-fill"
                :class="`metric-bar-fill--${row.tone}`"
                :style="{ width: `${row.percent}%` }"
              />
            </div>
            <small>{{ row.percent }}%</small>
          </div>
        </div>
      </article>

      <article class="glass-panel metric-chart-panel">
        <div class="section-heading">
          <h2>Status distribution</h2>
          <AppStatusPill label="Lifecycle" tone="neutral" />
        </div>
        <div class="metric-bar-list">
          <div v-for="row in statusRows" :key="row.label" class="metric-bar-row">
            <div class="metric-bar-meta">
              <span>{{ row.label }}</span>
              <strong>{{ row.count }}</strong>
            </div>
            <div class="metric-bar-track">
              <span
                class="metric-bar-fill"
                :class="`metric-bar-fill--${row.tone}`"
                :style="{ width: `${row.percent}%` }"
              />
            </div>
            <small>{{ row.percent }}%</small>
          </div>
        </div>
      </article>

      <article class="glass-panel metric-chart-panel">
        <div class="section-heading">
          <h2>Delivery status</h2>
          <AppStatusPill :label="`${deliveryFailures} failures`" :tone="deliveryFailures > 0 ? 'danger' : 'success'" />
        </div>
        <div class="metric-bar-list">
          <div v-for="row in deliveryRows" :key="row.label" class="metric-bar-row">
            <div class="metric-bar-meta">
              <span>{{ row.label }}</span>
              <strong>{{ row.count }}</strong>
            </div>
            <div class="metric-bar-track">
              <span
                class="metric-bar-fill"
                :class="`metric-bar-fill--${row.tone}`"
                :style="{ width: `${row.percent}%` }"
              />
            </div>
            <small>{{ row.percent }}%</small>
          </div>
        </div>
      </article>

      <article class="glass-panel metric-chart-panel">
        <div class="section-heading">
          <h2>Delivery channels</h2>
          <AppStatusPill label="Slack and tickets" tone="neutral" />
        </div>
        <div class="metric-ring-grid">
          <div
            v-for="row in deliveryChannelRows"
            :key="row.label"
            class="metric-ring-card"
          >
            <div
              class="metric-ring"
              :class="`metric-ring--${row.tone}`"
              :style="{ '--metric-percent': `${row.percent}%` }"
            >
              <strong>{{ row.count }}</strong>
            </div>
            <span>{{ row.label }}</span>
            <small>{{ row.percent }}%</small>
          </div>
        </div>
      </article>

      <article class="glass-panel metric-chart-panel metric-chart-panel--wide">
        <div class="section-heading">
          <h2>Delivery failures</h2>
          <AppStatusPill :label="String(failedDeliveryIncidents.length)" :tone="deliveryFailures > 0 ? 'danger' : 'success'" />
        </div>

        <div v-if="failedDeliveryIncidents.length === 0" class="empty-state-row metric-empty-row">
          No failed delivery records in the selected metric scope.
        </div>
        <div v-else class="metric-failure-list">
          <div
            v-for="incident in failedDeliveryIncidents"
            :key="incident.id"
            class="metric-failure-row"
          >
            <NuxtLink :to="`/incidents/${incident.id}`">
              {{ incident.title }}
            </NuxtLink>
            <AppStatusPill :label="deliveryStatus(incident)" :tone="statusTone(deliveryStatus(incident))" />
            <span>{{ deliveryError(incident) }}</span>
          </div>
        </div>
      </article>
    </div>
  </section>
</template>
