<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { IncidentResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'
type IncidentStateFilter = 'open' | 'resolved' | 'all'

const backend = useBackendApi()
const incidentsState = useClientAsyncState<IncidentResponse[]>()

const stateFilter = ref<IncidentStateFilter>('open')
const statusFilter = ref('all')
const severityFilter = ref('all')
const serviceFilter = ref('all')
const deliveryFilter = ref('all')
const resolvingIncidentIds = ref<Set<string>>(new Set())
const incidentActionError = ref<string | null>(null)

const incidents = computed(() => incidentsState.data.value ?? [])
const stateScopedIncidents = computed(() =>
  incidents.value.filter((incident) => matchesStateFilter(stateFilter.value, incident))
)

const filteredIncidents = computed(() =>
  stateScopedIncidents.value
    .filter((incident) => {
      return (
        matchesFilter(statusFilter.value, incident.status) &&
        matchesFilter(severityFilter.value, incident.severity) &&
        matchesFilter(serviceFilter.value, incident.service_name) &&
        matchesFilter(deliveryFilter.value, deliveryStatus(incident))
      )
    })
    .sort((left, right) => {
      const attentionDelta = Number(incidentNeedsAttention(right)) - Number(incidentNeedsAttention(left))
      if (attentionDelta !== 0) {
        return attentionDelta
      }
      return incidentTimestamp(right) - incidentTimestamp(left)
    })
)

const statusOptions = computed(() => uniqueOptions(stateScopedIncidents.value.map((incident) => incident.status)))
const severityOptions = computed(() => uniqueOptions(stateScopedIncidents.value.map((incident) => incident.severity)))
const serviceOptions = computed(() => uniqueOptions(stateScopedIncidents.value.map((incident) => incident.service_name)))
const deliveryOptions = computed(() =>
  uniqueOptions(stateScopedIncidents.value.map((incident) => deliveryStatus(incident)))
)

const totalIncidentCount = computed(() => stateScopedIncidents.value.length)
const needsAttentionCount = computed(
  () => stateScopedIncidents.value.filter((incident) => incidentNeedsAttention(incident)).length
)
const analysisCompleteCount = computed(
  () => stateScopedIncidents.value.filter((incident) => analysisComplete(incident)).length
)
const deliveredIncidentCount = computed(
  () => stateScopedIncidents.value.filter((incident) => deliveryStatus(incident) === 'sent').length
)

const summaryCards = computed(() => [
  {
    label: stateFilter.value === 'resolved'
      ? 'Resolved incidents'
      : stateFilter.value === 'all'
        ? 'Total incidents'
        : 'Open incidents',
    value: String(totalIncidentCount.value),
    note: stateFilter.value === 'all'
      ? 'Detected incidents in history'
      : 'Current incident state',
    tone: 'neutral' as StatusTone
  },
  {
    label: 'Needs attention',
    value: String(needsAttentionCount.value),
    note: 'Failed, in progress, or not delivered',
    tone: needsAttentionCount.value > 0 ? 'warning' as StatusTone : 'success' as StatusTone
  },
  {
    label: 'Analysis complete',
    value: String(analysisCompleteCount.value),
    note: 'Ready for delivery or review',
    tone: analysisCompleteCount.value > 0 ? 'success' as StatusTone : 'neutral' as StatusTone
  },
  {
    label: 'Delivered',
    value: String(deliveredIncidentCount.value),
    note: 'Slack or ticket delivery sent',
    tone: deliveredIncidentCount.value > 0 ? 'success' as StatusTone : 'neutral' as StatusTone
  }
])

const incidentQueueStateItems = computed(() => [
  {
    label: 'Queued',
    value: String(filteredIncidents.value.filter((incident) => incident.status === 'queued').length),
    tone: filteredIncidents.value.some((incident) => incident.status === 'queued') ? 'warning' : 'neutral'
  },
  {
    label: 'Analyzing',
    value: String(
      filteredIncidents.value.filter((incident) => incident.status === 'analyzing').length
    ),
    tone: filteredIncidents.value.some((incident) => incident.status === 'analyzing') ? 'warning' : 'neutral'
  },
  {
    label: 'Failed',
    value: String(filteredIncidents.value.filter((incident) => incident.status === 'failed').length),
    tone: filteredIncidents.value.some((incident) => incident.status === 'failed') ? 'danger' : 'neutral'
  },
  {
    label: 'Analysis complete',
    value: String(
      filteredIncidents.value.filter((incident) =>
        ['analysis_completed', 'notified', 'completed'].includes(incident.status)
      ).length
    ),
    tone: filteredIncidents.value.some((incident) =>
      ['analysis_completed', 'notified', 'completed'].includes(incident.status)
    )
      ? 'success'
      : 'neutral'
  }
])

async function refreshIncidents() {
  await incidentsState.execute(() => backend.listIncidents())
}

async function resolveIncidentRow(incident: IncidentResponse) {
  if (incident.resolved_at || resolvingIncidentIds.value.has(incident.id)) {
    return
  }

  incidentActionError.value = null
  resolvingIncidentIds.value = new Set([...resolvingIncidentIds.value, incident.id])

  try {
    const resolved = await backend.resolveIncident(incident.id)
    incidentsState.data.value = incidents.value.map((item) =>
      item.id === resolved.id ? resolved : item
    )
  } catch (error) {
    incidentActionError.value = normalizeClientError(error).message
  } finally {
    const nextResolvingIds = new Set(resolvingIncidentIds.value)
    nextResolvingIds.delete(incident.id)
    resolvingIncidentIds.value = nextResolvingIds
  }
}

function matchesFilter(filter: string, value?: string | null): boolean {
  return filter === 'all' || value === filter
}

function matchesStateFilter(filter: IncidentStateFilter, incident: IncidentResponse): boolean {
  if (filter === 'all') {
    return true
  }
  const resolved = isIncidentResolved(incident)
  return filter === 'resolved' ? resolved : !resolved
}

function isIncidentResolved(incident: IncidentResponse): boolean {
  return Boolean(incident.resolved_at)
}

function isResolvingIncident(incidentId: string): boolean {
  return resolvingIncidentIds.value.has(incidentId)
}

function uniqueOptions(values: Array<string | null | undefined>): string[] {
  return Array.from(new Set(values.filter((value): value is string => Boolean(value)))).sort()
}

function deliveryStatus(incident: IncidentResponse): string {
  return incident.delivery_state?.overall_status ?? 'not_started'
}

function deliveryLink(incident: IncidentResponse, type: 'slack' | 'ticket'): string | null {
  return incident.delivery_state?.[type]?.external_url ?? null
}

function hasDeliveryLinks(incident: IncidentResponse): boolean {
  return Boolean(deliveryLink(incident, 'slack') || deliveryLink(incident, 'ticket'))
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
  if (isIncidentResolved(incident)) {
    return false
  }
  return (
    ['queued', 'analyzing', 'failed'].includes(incident.status) ||
    deliveryFailed(incident) ||
    (analysisComplete(incident) && deliveryStatus(incident) !== 'sent')
  )
}

function incidentTimestamp(incident: IncidentResponse): number {
  return new Date(incident.last_seen_at ?? incident.updated_at ?? incident.created_at).getTime()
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

function formatStatusLabel(value?: string | null): string {
  if (!value) {
    return 'Not started'
  }
  const labels: Record<string, string> = {
    analysis_completed: 'Analysis complete',
    analyzing: 'Analyzing',
    cancelled: 'Cancelled',
    completed: 'Completed',
    failed: 'Failed',
    new: 'New',
    notified: 'Notified',
    queued: 'Queued',
    running: 'Running',
    sent: 'Sent',
    skipped: 'Skipped',
    not_started: 'Not delivered'
  }
  return labels[value] ?? value.replaceAll('_', ' ')
}

function formatSeverityLabel(value?: string | null): string {
  if (!value) {
    return 'Unknown'
  }
  return value.charAt(0).toUpperCase() + value.slice(1)
}

function formatDateTime(value?: string | null): string {
  if (!value) {
    return '-'
  }
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  }).format(new Date(value))
}

onMounted(() => {
  void refreshIncidents()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <h1>Incident Queue</h1>
        <p class="page-intro">
          Review detected incidents, analysis status, and delivery progress.
        </p>
      </div>
      <div class="page-actions">
        <button
          class="button-secondary"
          type="button"
          :disabled="incidentsState.isPending.value"
          @click="refreshIncidents"
        >
          Refresh
        </button>
      </div>
    </header>

    <div v-if="incidentsState.error.value" class="alert-panel alert-panel--danger">
      <strong>Incident request failed</strong>
      <span>{{ incidentsState.error.value.message }}</span>
    </div>

    <div class="dashboard-grid dashboard-grid--four">
      <article
        v-for="card in summaryCards"
        :key="card.label"
        class="data-card incident-summary-card"
        :class="`incident-summary-card--${card.tone}`"
      >
        <div class="incident-summary-card-heading">
          <p class="metric-label">{{ card.label }}</p>
          <span class="state-dot" :class="`state-dot--${card.tone}`" />
        </div>
        <p class="metric-value">{{ card.value }}</p>
        <p class="metric-note">{{ card.note }}</p>
      </article>
    </div>

    <div class="glass-panel">
      <div class="section-heading">
        <div class="section-title-block">
          <h2>Incident list</h2>
          <p>Filter incidents by state, service, severity, status, and delivery outcome.</p>
        </div>
        <AppStatusPill :label="`${filteredIncidents.length} shown`" tone="neutral" />
      </div>

      <div v-if="incidentActionError" class="alert-panel alert-panel--danger">
        <strong>Incident action failed</strong>
        <span>{{ incidentActionError }}</span>
      </div>

      <div class="incident-filter-bar" aria-label="Incident filters">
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

      <section class="incident-analysis-summary">
        <div class="incident-analysis-summary-header">
          <span>Analysis status</span>
        </div>
        <div class="workflow-state-strip workflow-state-strip--compact">
          <div
            v-for="item in incidentQueueStateItems"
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
      </section>

      <div class="incident-table-shell" role="table" aria-label="Incident list">
        <div class="incident-table-row incident-table-row--head" role="row">
          <span role="columnheader">Incident</span>
          <span role="columnheader">Service</span>
          <span role="columnheader">Severity</span>
          <span role="columnheader">Status</span>
          <span role="columnheader">Occurrences</span>
          <span role="columnheader">Delivery</span>
          <span role="columnheader">Links</span>
          <span role="columnheader">Last seen</span>
          <span role="columnheader">Actions</span>
        </div>

        <div v-if="incidentsState.isPending.value" class="empty-state-row">
          Loading incidents.
        </div>
        <div v-else-if="incidents.length === 0" class="empty-state-row">
          No incidents detected yet.
        </div>
        <div v-else-if="filteredIncidents.length === 0" class="empty-state-row">
          No incidents match the selected filters.
        </div>
        <template v-else>
          <div
            v-for="incident in filteredIncidents"
            :key="incident.id"
            class="incident-table-row"
            role="row"
          >
            <span class="incident-title-cell" role="cell">
              <NuxtLink :to="`/incidents/${incident.id}`">
                {{ incident.title }}
              </NuxtLink>
            </span>
            <span role="cell">{{ incident.service_name }}</span>
            <span role="cell">
              <AppStatusPill :label="formatSeverityLabel(incident.severity)" :tone="severityTone(incident.severity)" />
            </span>
            <span role="cell">
              <AppStatusPill :label="formatStatusLabel(incident.status)" :tone="statusTone(incident.status)" />
            </span>
            <span role="cell">{{ incident.occurrence_count }}</span>
            <span role="cell">
              <AppStatusPill
                :label="formatStatusLabel(deliveryStatus(incident))"
                :tone="statusTone(deliveryStatus(incident))"
              />
            </span>
            <span class="incident-link-cell" role="cell">
              <a
                v-if="deliveryLink(incident, 'slack')"
                :href="deliveryLink(incident, 'slack') ?? undefined"
                target="_blank"
                rel="noreferrer"
              >
                Slack
                <svg class="external-link-icon" viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M10 2h4v4h-1.4V4.4L7.2 9.8l-1-1 5.4-5.4H10V2Z" />
                  <path d="M3.5 3.5h4V5h-3v6.5H11v-3h1.5v4.5h-9.5V3.5Z" />
                </svg>
              </a>
              <a
                v-if="deliveryLink(incident, 'ticket')"
                :href="deliveryLink(incident, 'ticket') ?? undefined"
                target="_blank"
                rel="noreferrer"
              >
                Ticket
                <svg class="external-link-icon" viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M10 2h4v4h-1.4V4.4L7.2 9.8l-1-1 5.4-5.4H10V2Z" />
                  <path d="M3.5 3.5h4V5h-3v6.5H11v-3h1.5v4.5h-9.5V3.5Z" />
                </svg>
              </a>
              <span v-if="!hasDeliveryLinks(incident)">No links</span>
            </span>
            <span role="cell">{{ formatDateTime(incident.last_seen_at) }}</span>
            <span class="incident-action-cell" role="cell">
              <button
                class="icon-action incident-resolve-button"
                :class="{ 'incident-resolve-button--resolved': isIncidentResolved(incident) }"
                type="button"
                :disabled="isIncidentResolved(incident) || isResolvingIncident(incident.id)"
                :title="isIncidentResolved(incident) ? 'Resolved' : 'Resolve incident'"
                :aria-label="isIncidentResolved(incident) ? 'Incident resolved' : `Resolve ${incident.title}`"
                @click="resolveIncidentRow(incident)"
              >
                <svg class="incident-resolve-icon" viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M6.4 11.3 2.9 7.8l1-1 2.5 2.5 5.7-5.7 1 1-6.7 6.7Z" />
                </svg>
              </button>
            </span>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>
