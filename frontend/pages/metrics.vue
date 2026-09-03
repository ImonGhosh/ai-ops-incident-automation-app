<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { IncidentResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'
type IncidentStateFilter = 'open' | 'resolved' | 'all'

type DistributionRow = {
  label: string
  count: number
  percent: number
  tone: StatusTone
}

type SeverityBucketKey = 'critical' | 'high' | 'medium' | 'low' | 'unknown'

type SeverityBucketRow = {
  key: SeverityBucketKey
  label: string
  count: number
  percent: number
  tone: StatusTone
}

const STANDARD_SEVERITY_BUCKETS: Array<Omit<SeverityBucketRow, 'count' | 'percent'>> = [
  { key: 'critical', label: 'Critical', tone: 'danger' },
  { key: 'high', label: 'High', tone: 'danger' },
  { key: 'medium', label: 'Medium', tone: 'warning' },
  { key: 'low', label: 'Low', tone: 'success' }
]
const UNKNOWN_SEVERITY_BUCKET: Omit<SeverityBucketRow, 'count' | 'percent'> = {
  key: 'unknown',
  label: 'Unknown',
  tone: 'neutral'
}

const backend = useBackendApi()
const incidentsState = useClientAsyncState<IncidentResponse[]>()

const stateFilter = ref<IncidentStateFilter>('open')
const statusFilter = ref('all')
const severityFilter = ref('all')
const serviceFilter = ref('all')
const deliveryFilter = ref('all')

const incidents = computed(() => incidentsState.data.value ?? [])
const stateScopedIncidents = computed(() =>
  incidents.value.filter((incident) => matchesStateFilter(stateFilter.value, incident))
)
const filteredIncidents = computed(() =>
  stateScopedIncidents.value.filter((incident) => {
    return (
      matchesFilter(statusFilter.value, incident.status) &&
      matchesSeverityFilter(severityFilter.value, incident.severity) &&
      matchesFilter(serviceFilter.value, incident.service_name) &&
      matchesFilter(deliveryFilter.value, deliveryStatus(incident))
    )
  })
)

const statusOptions = computed(() => uniqueOptions(stateScopedIncidents.value.map((incident) => incident.status)))
const severityOptions = computed(() => {
  const hasUnknown = stateScopedIncidents.value.some(
    (incident) => normalizeSeverityBucketKey(incident.severity) === 'unknown'
  )
  const options = STANDARD_SEVERITY_BUCKETS.map((bucket) => bucket.key)
  return hasUnknown ? [...options, UNKNOWN_SEVERITY_BUCKET.key] : options
})
const serviceOptions = computed(() => uniqueOptions(stateScopedIncidents.value.map((incident) => incident.service_name)))
const deliveryOptions = computed(() =>
  uniqueOptions(stateScopedIncidents.value.map((incident) => deliveryStatus(incident)))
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
const needsAttention = computed(
  () => filteredIncidents.value.filter((incident) => incidentNeedsAttention(incident)).length
)
const summaryCards = computed(() => [
  {
    label: stateFilter.value === 'resolved'
      ? 'Resolved incidents'
      : stateFilter.value === 'all'
        ? 'Total incidents'
        : 'Open incidents',
    value: String(visibleCount.value),
    note: `${stateScopedIncidents.value.length} incidents before filters`,
    tone: 'neutral' as StatusTone
  },
  {
    label: 'Occurrences',
    value: String(totalOccurrences.value),
    note: 'Total log occurrences',
    tone: totalOccurrences.value > 0 ? 'warning' as StatusTone : 'neutral' as StatusTone
  },
  {
    label: 'Analysis complete',
    value: String(analysisCompleted.value),
    note: 'Incidents ready for review',
    tone: analysisCompleted.value > 0 ? 'success' as StatusTone : 'neutral' as StatusTone
  },
  {
    label: 'Needs attention',
    value: String(needsAttention.value),
    note: 'Failed or pending delivery',
    tone: needsAttention.value > 0 ? 'warning' as StatusTone : 'success' as StatusTone
  },
  {
    label: 'Slack sent',
    value: String(slackSent.value),
    note: 'Incident notifications',
    tone: slackSent.value > 0 ? 'success' as StatusTone : 'neutral' as StatusTone
  },
  {
    label: 'Tickets created',
    value: String(ticketsCreated.value),
    note: 'Ticket delivery sent',
    tone: ticketsCreated.value > 0 ? 'success' as StatusTone : 'neutral' as StatusTone
  }
])

const severityBuckets = computed<SeverityBucketRow[]>(() => {
  const counts = countBy(filteredIncidents.value, (incident) =>
    normalizeSeverityBucketKey(incident.severity)
  )
  const rows = STANDARD_SEVERITY_BUCKETS.map((bucket) => ({
    ...bucket,
    count: counts[bucket.key] ?? 0,
    percent: percentOf(counts[bucket.key] ?? 0, visibleCount.value)
  }))
  const unknownCount = counts[UNKNOWN_SEVERITY_BUCKET.key] ?? 0
  if (unknownCount > 0) {
    rows.push({
      ...UNKNOWN_SEVERITY_BUCKET,
      count: unknownCount,
      percent: percentOf(unknownCount, visibleCount.value)
    })
  }
  return rows
})
const maxSeverityCount = computed(() =>
  Math.max(1, ...severityBuckets.value.map((bucket) => bucket.count))
)
const statusRows = computed(() =>
  distributionRows(
    countBy(filteredIncidents.value, (incident) => incident.status),
    visibleCount.value,
    statusTone
  )
)

const statusChartStyle = computed(() => ({
  background: chartGradient(statusRows.value)
}))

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
    tone: 'success' as StatusTone
  },
  {
    label: 'Tickets created',
    count: ticketsCreated.value,
    tone: 'success' as StatusTone
  },
  {
    label: 'Delivery failures',
    count: deliveryFailures.value,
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

async function refreshMetrics() {
  await incidentsState.execute(() => backend.listIncidents())
}

function resetFilters() {
  stateFilter.value = 'open'
  statusFilter.value = 'all'
  severityFilter.value = 'all'
  serviceFilter.value = 'all'
  deliveryFilter.value = 'all'
}

function matchesFilter(filter: string, value?: string | null): boolean {
  return filter === 'all' || value === filter
}

function matchesSeverityFilter(filter: string, value?: string | null): boolean {
  return filter === 'all' || normalizeSeverityBucketKey(value) === filter
}

function matchesStateFilter(filter: IncidentStateFilter, incident: IncidentResponse): boolean {
  if (filter === 'all') {
    return true
  }
  const resolved = Boolean(incident.resolved_at)
  return filter === 'resolved' ? resolved : !resolved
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

function chartGradient(rows: DistributionRow[]): string {
  if (!rows.length) {
    return 'rgba(16, 20, 23, 0.08)'
  }
  let offset = 0
  const segments = rows.map((row) => {
    const start = offset
    offset += row.percent
    return `${toneColor(row.tone)} ${start}% ${offset}%`
  })
  if (offset < 100) {
    segments.push(`rgba(16, 20, 23, 0.08) ${offset}% 100%`)
  }
  return `conic-gradient(${segments.join(', ')})`
}

function toneColor(tone: StatusTone): string {
  const colors: Record<StatusTone, string> = {
    neutral: 'var(--color-running)',
    success: 'var(--color-success)',
    warning: 'var(--color-warning)',
    danger: 'var(--color-danger)'
  }
  return colors[tone]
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

function analysisComplete(incident: IncidentResponse): boolean {
  return ['analysis_completed', 'notified', 'completed'].includes(incident.status)
}

function deliveryFailed(incident: IncidentResponse): boolean {
  return (
    deliveryStatus(incident) === 'failed' ||
    incident.delivery_state?.slack?.status === 'failed' ||
    incident.delivery_state?.ticket?.status === 'failed'
  )
}

function incidentNeedsAttention(incident: IncidentResponse): boolean {
  if (incident.resolved_at) {
    return false
  }
  return (
    ['queued', 'analyzing', 'failed'].includes(incident.status) ||
    deliveryFailed(incident) ||
    (analysisComplete(incident) && deliveryStatus(incident) !== 'sent')
  )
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

function normalizeSeverityBucketKey(severity?: string | null): SeverityBucketKey {
  const normalized = severity?.trim().toLowerCase()
  if (
    normalized === 'critical' ||
    normalized === 'high' ||
    normalized === 'medium' ||
    normalized === 'low'
  ) {
    return normalized
  }
  return 'unknown'
}

function severityBarHeight(count: number): string {
  if (count <= 0) {
    return '0%'
  }
  return `${Math.max(22, Math.round((count / maxSeverityCount.value) * 100))}%`
}

function formatStatusLabel(value?: string | null): string {
  if (!value) {
    return 'Unknown'
  }
  const labels: Record<string, string> = {
    analysis_completed: 'Analysis Completed',
    analyzing: 'Analyzing',
    cancelled: 'Cancelled',
    completed: 'Completed',
    failed: 'Failed',
    new: 'New',
    notified: 'Notified',
    not_started: 'Not Started',
    queued: 'Queued',
    running: 'Running',
    sent: 'Sent',
    skipped: 'Skipped'
  }
  return labels[value] ?? value.replaceAll('_', ' ')
}

function formatSeverityLabel(value?: string | null): string {
  if (!value) {
    return 'Unknown'
  }
  const normalized = normalizeSeverityBucketKey(value)
  if (normalized !== 'unknown') {
    return STANDARD_SEVERITY_BUCKETS.find((bucket) => bucket.key === normalized)?.label ?? 'Unknown'
  }
  return 'Unknown'
}

onMounted(() => {
  void refreshMetrics()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <h1>Incident Metrics</h1>
        <p class="page-intro">
          Track incident volume, analysis outcomes, and delivery performance.
        </p>
      </div>
      <div class="page-actions">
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

    <div class="glass-panel">
      <div class="section-heading">
        <div class="section-title-block">
          <h2>Metric scope</h2>
          <p>Filter dashboard totals by incident state, lifecycle status, service, severity, and delivery outcome.</p>
        </div>
        <button class="button-secondary" type="button" @click="resetFilters">
          Reset
        </button>
      </div>

      <div class="incident-filter-bar" aria-label="Metric filters">
        <label class="form-field">
          <span>State</span>
          <select v-model="stateFilter">
            <option value="open">Open</option>
            <option value="resolved">Resolved</option>
            <option value="all">All</option>
          </select>
        </label>
        <label class="form-field">
          <span>Status</span>
          <select v-model="statusFilter">
            <option value="all">All statuses</option>
            <option v-for="option in statusOptions" :key="option" :value="option">
              {{ formatStatusLabel(option) }}
            </option>
          </select>
        </label>
        <label class="form-field">
          <span>Severity</span>
          <select v-model="severityFilter">
            <option value="all">All severities</option>
            <option v-for="option in severityOptions" :key="option" :value="option">
              {{ formatSeverityLabel(option) }}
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
          <span>Delivery</span>
          <select v-model="deliveryFilter">
            <option value="all">All delivery states</option>
            <option v-for="option in deliveryOptions" :key="option" :value="option">
              {{ formatStatusLabel(option) }}
            </option>
          </select>
        </label>
      </div>
    </div>

    <div class="dashboard-grid dashboard-grid--six">
      <article
        v-for="card in summaryCards"
        :key="card.label"
        class="data-card metric-summary-card"
        :class="`metric-summary-card--${card.tone}`"
      >
        <div class="metric-summary-card-heading">
          <p class="metric-label">{{ card.label }}</p>
          <span class="state-dot" :class="`state-dot--${card.tone}`" />
        </div>
        <p class="metric-value">{{ card.value }}</p>
        <p class="metric-note">{{ card.note }}</p>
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
        </div>
        <div class="metric-severity-histogram">
          <div
            v-for="bucket in severityBuckets"
            :key="bucket.key"
            class="metric-severity-bin"
          >
            <div class="metric-severity-bar-track">
              <div
                v-if="bucket.count > 0"
                class="metric-severity-bar"
                :class="`metric-severity-bar--${bucket.tone}`"
                :style="{ height: severityBarHeight(bucket.count) }"
              >
                <span>{{ bucket.count }}</span>
              </div>
            </div>
            <strong>{{ bucket.label }}</strong>
            <small>{{ bucket.percent }}%</small>
          </div>
        </div>
      </article>

      <article class="glass-panel metric-chart-panel">
        <div class="section-heading">
          <h2>Status distribution</h2>
        </div>
        <div class="metric-status-donut-layout">
          <div class="metric-status-donut" :style="statusChartStyle">
            <div>
              <strong>{{ visibleCount }}</strong>
              <span>incidents</span>
            </div>
          </div>
          <div class="metric-status-legend">
            <div
              v-for="row in statusRows"
              :key="row.label"
              class="metric-status-legend-row"
            >
              <span
                class="metric-status-accent"
                :class="`metric-status-accent--${row.tone}`"
              />
              <strong>{{ formatStatusLabel(row.label) }}</strong>
              <em>{{ row.count }}</em>
              <small>{{ row.percent }}%</small>
            </div>
          </div>
        </div>
      </article>

      <article class="glass-panel metric-chart-panel metric-chart-panel--wide metric-delivery-panel">
        <div class="section-heading">
          <div class="section-title-block">
            <h2>Delivery performance</h2>
            <p>Track delivery state, Slack notifications, ticket creation, and failed delivery records.</p>
          </div>
        </div>

        <div class="metric-delivery-layout">
          <section class="metric-delivery-status">
            <h3>Delivery status</h3>
            <div class="metric-bar-list">
              <div v-for="row in deliveryRows" :key="row.label" class="metric-bar-row">
                <div class="metric-bar-meta">
                  <span>{{ formatStatusLabel(row.label) }}</span>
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
          </section>

          <section class="metric-delivery-channels">
            <h3>Channels</h3>
            <div class="metric-channel-grid">
              <div
                v-for="row in deliveryChannelRows"
                :key="row.label"
                class="metric-channel-card"
                :class="`metric-channel-card--${row.tone}`"
              >
                <span>{{ row.label }}</span>
                <strong>{{ row.count }}</strong>
              </div>
            </div>
          </section>

        </div>

        <section class="metric-delivery-failures">
          <div class="metric-delivery-failures-heading">
            <h3>Delivery failures</h3>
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
              <AppStatusPill
                :label="formatStatusLabel(deliveryStatus(incident))"
                :tone="statusTone(deliveryStatus(incident))"
              />
              <span>{{ deliveryError(incident) }}</span>
            </div>
          </div>
        </section>
      </article>
    </div>
  </section>
</template>
