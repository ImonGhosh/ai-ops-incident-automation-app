<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { IncidentResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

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
const incidentQueueStateItems = computed(() => [
  {
    label: 'Queued',
    value: String(filteredIncidents.value.filter((incident) => incident.status === 'queued').length),
    tone: filteredIncidents.value.some((incident) => incident.status === 'queued') ? 'warning' : 'neutral'
  },
  {
    label: 'Running',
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
    label: 'Completed',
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
    return 'Loading incidents'
  }
  if (incidentsState.isError.value) {
    return 'Incident API unavailable'
  }
  return `${filteredIncidents.value.length} of ${incidents.value.length} incidents`
})

async function refreshIncidents() {
  await incidentsState.execute(() => backend.listIncidents())
}

function matchesFilter(filter: string, value?: string | null): boolean {
  return filter === 'all' || value === filter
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
        <p class="eyebrow">Incidents</p>
        <h1>Incident queue</h1>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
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
      <article class="data-card">
        <p class="metric-label">Detected</p>
        <p class="metric-value">{{ incidents.length }}</p>
        <p class="metric-note">Total incidents</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Visible</p>
        <p class="metric-value">{{ filteredIncidents.length }}</p>
        <p class="metric-note">After filters</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Notifications</p>
        <p class="metric-value">
          {{ incidents.filter((incident) => incident.delivery_state?.slack?.status === 'sent').length }}
        </p>
        <p class="metric-note">Slack sent</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Tickets</p>
        <p class="metric-value">
          {{ incidents.filter((incident) => incident.delivery_state?.ticket?.status === 'sent').length }}
        </p>
        <p class="metric-note">Ticket sent</p>
      </article>
    </div>

    <div class="glass-panel">
      <div class="section-heading">
        <h2>Incident list</h2>
        <AppStatusPill label="Client-side filters" tone="neutral" />
      </div>

      <div class="incident-filter-bar" aria-label="Incident filters">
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

      <div class="incident-table-shell" role="table" aria-label="Incident list">
        <div class="incident-table-row incident-table-row--head" role="row">
          <span role="columnheader">Incident</span>
          <span role="columnheader">Service</span>
          <span role="columnheader">Environment</span>
          <span role="columnheader">Severity</span>
          <span role="columnheader">Status</span>
          <span role="columnheader">Count</span>
          <span role="columnheader">Delivery</span>
          <span role="columnheader">Links</span>
          <span role="columnheader">Last seen</span>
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
              <small>{{ incident.summary ?? incident.id }}</small>
            </span>
            <span role="cell">{{ incident.service_name }}</span>
            <span role="cell">{{ incident.environment }}</span>
            <span role="cell">
              <AppStatusPill :label="incident.severity" :tone="severityTone(incident.severity)" />
            </span>
            <span role="cell">
              <AppStatusPill :label="incident.status" :tone="statusTone(incident.status)" />
            </span>
            <span role="cell">{{ incident.occurrence_count }}</span>
            <span role="cell">
              <AppStatusPill
                :label="deliveryStatus(incident)"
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
              </a>
              <span v-else>Slack</span>
              <a
                v-if="deliveryLink(incident, 'ticket')"
                :href="deliveryLink(incident, 'ticket') ?? undefined"
                target="_blank"
                rel="noreferrer"
              >
                Ticket
              </a>
              <span v-else>Ticket</span>
            </span>
            <span role="cell">{{ formatDateTime(incident.last_seen_at) }}</span>
          </div>
        </template>
      </div>
    </div>
  </section>
</template>
