<script setup lang="ts">
import { computed, onMounted } from 'vue'
import type { IncidentResponse, SetupStatusResponse } from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

type OverviewCard = {
  label: string
  value: string
  note: string
  tone: StatusTone
}

type NextAction = {
  label: string
  description: string
  to: string
  tone: StatusTone
}

const backend = useBackendApi()
const setupState = useClientAsyncState<SetupStatusResponse>()
const incidentsState = useClientAsyncState<IncidentResponse[]>()

const setup = computed(() => setupState.data.value)
const incidents = computed(() => incidentsState.data.value ?? [])

const openIncidents = computed(() =>
  incidents.value.filter((incident) => !incident.resolved_at)
)

const recentOpenIncidents = computed(() =>
  [...openIncidents.value]
    .sort((a, b) => sortableDate(b.last_seen_at ?? b.updated_at) - sortableDate(a.last_seen_at ?? a.updated_at))
    .slice(0, 5)
)

const openIncidentCount = computed(() => openIncidents.value.length)
const criticalHighCount = computed(
  () =>
    incidents.value.filter((incident) =>
      ['critical', 'high'].includes(incident.severity.toLowerCase())
    ).length
)
const awaitingAnalysisCount = computed(
  () =>
    incidents.value.filter((incident) =>
      ['new', 'queued', 'analyzing'].includes(incident.status)
    ).length
)
const deliveryFailureCount = computed(() =>
  incidents.value.reduce((count, incident) => {
    const slackFailed = incident.delivery_state?.slack?.status === 'failed' ? 1 : 0
    const ticketFailed = incident.delivery_state?.ticket?.status === 'failed' ? 1 : 0
    return count + slackFailed + ticketFailed
  }, 0)
)

const readinessCards = computed<OverviewCard[]>(() => {
  const currentSetup = setup.value

  if (!currentSetup) {
    const tone = setupState.isError.value ? 'danger' : 'warning'
    const value = setupState.isError.value ? 'Unavailable' : 'Loading'
    return [
      {
        label: 'Workflow',
        value,
        note: 'Checking end-to-end readiness',
        tone
      },
      {
        label: 'Repository',
        value,
        note: 'Checking code context',
        tone
      },
      {
        label: 'Log source',
        value,
        note: 'Checking Loki connection',
        tone
      },
      {
        label: 'Delivery',
        value,
        note: 'Checking Slack and ticket setup',
        tone
      }
    ]
  }

  const repositoryValue = currentSetup.readiness.repository_configured
    ? currentSetup.readiness.repository_synced
      ? 'Synced'
      : 'Needs sync'
    : 'Not connected'
  const repositoryTone = currentSetup.readiness.repository_configured
    ? currentSetup.readiness.repository_synced && currentSetup.readiness.repository_snapshot_files_available
      ? 'success'
      : 'warning'
    : 'danger'

  const lokiValue = currentSetup.readiness.loki_configured
    ? currentSetup.readiness.loki_credentials_configured
      ? 'Connected'
      : 'Needs credentials'
    : 'Not connected'
  const deliveryReadyCount = [currentSetup.slack.configured, currentSetup.ticket.configured].filter(Boolean).length

  return [
    {
      label: 'Workflow',
      value: currentSetup.readiness.full_workflow_ready ? 'Ready' : 'Needs setup',
      note: workflowReadinessNote(currentSetup),
      tone: currentSetup.readiness.full_workflow_ready ? 'success' : 'warning'
    },
    {
      label: 'Repository',
      value: repositoryValue,
      note: repositoryNote(currentSetup),
      tone: repositoryTone
    },
    {
      label: 'Log source',
      value: lokiValue,
      note: currentSetup.loki?.environment
        ? `${currentSetup.loki.name} / ${currentSetup.loki.environment}`
        : 'Loki is required for detection',
      tone: currentSetup.readiness.loki_configured && currentSetup.readiness.loki_credentials_configured
        ? 'success'
        : 'warning'
    },
    {
      label: 'Delivery',
      value: currentSetup.readiness.delivery_ready
        ? 'Ready'
        : deliveryReadyCount > 0
          ? 'Partial'
          : 'Not configured',
      note: `${deliveryLabel(currentSetup.slack.configured, 'Slack')} / ${deliveryLabel(currentSetup.ticket.configured, 'Ticket')}`,
      tone: currentSetup.readiness.delivery_ready
        ? 'success'
        : deliveryReadyCount > 0
          ? 'warning'
          : 'neutral'
    }
  ]
})

const incidentSnapshotCards = computed<OverviewCard[]>(() => [
  {
    label: 'Open incidents',
    value: String(openIncidentCount.value),
    note: `${incidents.value.length} total detected`,
    tone: openIncidentCount.value > 0 ? 'warning' : 'success'
  },
  {
    label: 'Critical or high',
    value: String(criticalHighCount.value),
    note: 'Needs priority triage',
    tone: criticalHighCount.value > 0 ? 'danger' : 'success'
  },
  {
    label: 'Awaiting analysis',
    value: String(awaitingAnalysisCount.value),
    note: 'Pending root-cause output',
    tone: awaitingAnalysisCount.value > 0 ? 'warning' : 'success'
  },
  {
    label: 'Delivery failures',
    value: String(deliveryFailureCount.value),
    note: 'Slack or ticket errors',
    tone: deliveryFailureCount.value > 0 ? 'danger' : 'success'
  }
])

const nextAction = computed<NextAction>(() => {
  const currentSetup = setup.value

  if (setupState.isError.value) {
    return {
      label: 'Review setup status',
      description: 'The dashboard could not load readiness details from the backend.',
      to: '/setup',
      tone: 'danger'
    }
  }

  if (!currentSetup) {
    return {
      label: 'Loading readiness',
      description: 'Checking connections, repository sync, and delivery configuration.',
      to: '/setup',
      tone: 'warning'
    }
  }

  if (!currentSetup.readiness.repository_configured) {
    return {
      label: 'Connect a repository',
      description: 'Repository context is required before incidents can be analyzed.',
      to: '/setup',
      tone: 'warning'
    }
  }

  if (!currentSetup.readiness.repository_synced || !currentSetup.readiness.repository_snapshot_files_available) {
    return {
      label: 'Sync repository',
      description: 'Create a current snapshot so analysis has code context.',
      to: '/repository',
      tone: 'warning'
    }
  }

  if (!currentSetup.readiness.loki_configured || !currentSetup.readiness.loki_credentials_configured) {
    return {
      label: 'Finish log source setup',
      description: 'Loki connection and backend credentials are required for detection.',
      to: '/setup',
      tone: 'warning'
    }
  }

  if (!currentSetup.readiness.analysis_ready) {
    return {
      label: 'Complete processing setup',
      description: 'The agent runtime needs to be configured before analysis can run.',
      to: '/setup',
      tone: 'warning'
    }
  }

  if (!currentSetup.readiness.delivery_ready) {
    return {
      label: 'Complete delivery setup',
      description: 'Configure Slack and ticket delivery to close the incident loop.',
      to: '/setup',
      tone: 'warning'
    }
  }

  if (openIncidentCount.value > 0) {
    return {
      label: 'Review active incidents',
      description: 'Open incidents are waiting for triage, analysis, or delivery review.',
      to: '/incidents',
      tone: 'warning'
    }
  }

  return {
    label: 'Run detection',
    description: 'The workflow is ready. Start bounded Loki detection when you want to test the loop.',
    to: '/detection',
    tone: 'success'
  }
})

const overviewStatusLabel = computed(() => {
  if (setupState.isPending.value || incidentsState.isPending.value) {
    return 'Refreshing overview'
  }
  if (setupState.isError.value || incidentsState.isError.value) {
    return 'Overview needs attention'
  }
  return setup.value?.readiness.full_workflow_ready ? 'Workflow ready' : 'Setup needed'
})

const overviewTone = computed<StatusTone>(() => {
  if (setupState.isError.value || incidentsState.isError.value) {
    return 'danger'
  }
  if (setupState.isPending.value || incidentsState.isPending.value) {
    return 'warning'
  }
  return setup.value?.readiness.full_workflow_ready ? 'success' : 'warning'
})

const isRefreshing = computed(() => setupState.isPending.value || incidentsState.isPending.value)

const flowSteps = [
  {
    label: 'Detect logs',
    note: 'Loki matches production-like errors'
  },
  {
    label: 'Analyze context',
    note: 'The agent reads logs and repository snapshots'
  },
  {
    label: 'Generate findings',
    note: 'Root cause, evidence, and actions are structured'
  },
  {
    label: 'Notify teams',
    note: 'Slack messages and tickets are created'
  }
]

async function refreshOverview() {
  await Promise.all([
    setupState.execute(() => backend.getSetupStatus()),
    incidentsState.execute(() => backend.listIncidents())
  ])
}

function workflowReadinessNote(currentSetup: SetupStatusResponse): string {
  if (currentSetup.readiness.full_workflow_ready) {
    return 'Detection, analysis, and delivery are configured'
  }
  if (!currentSetup.readiness.repository_configured) {
    return 'Repository connection is missing'
  }
  if (!currentSetup.readiness.repository_synced) {
    return 'Repository snapshot is missing'
  }
  if (!currentSetup.readiness.repository_snapshot_files_available) {
    return 'Repository snapshot files are unavailable'
  }
  if (!currentSetup.readiness.loki_configured) {
    return 'Loki connection is missing'
  }
  if (!currentSetup.readiness.loki_credentials_configured) {
    return 'Loki credentials are missing in the backend'
  }
  if (!currentSetup.readiness.analysis_ready) {
    return 'Agent runtime is not ready'
  }
  if (!currentSetup.readiness.delivery_ready) {
    return 'Slack or ticket delivery is incomplete'
  }
  return 'Setup is incomplete'
}

function repositoryNote(currentSetup: SetupStatusResponse): string {
  if (!currentSetup.repository) {
    return 'Code context is required for analysis'
  }
  const repoName = `${currentSetup.repository.owner}/${currentSetup.repository.repo}`
  const commit = currentSetup.latest_repository_snapshot?.commit_sha?.slice(0, 7)
  return commit ? `${repoName} @ ${commit}` : repoName
}

function deliveryLabel(isConfigured: boolean, label: string): string {
  return isConfigured ? `${label} ready` : `${label} pending`
}

function deliveryStatus(incident: IncidentResponse): string {
  return incident.delivery_state?.overall_status ?? 'not_started'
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
  const normalizedSeverity = severity?.toLowerCase()
  if (normalizedSeverity === 'critical' || normalizedSeverity === 'high') {
    return 'danger'
  }
  if (normalizedSeverity === 'medium') {
    return 'warning'
  }
  if (normalizedSeverity === 'low') {
    return 'success'
  }
  return 'neutral'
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
  const normalized = value.trim().toLowerCase()
  const labels: Record<string, string> = {
    critical: 'Critical',
    high: 'High',
    medium: 'Medium',
    low: 'Low'
  }
  return labels[normalized] ?? formatStatusLabel(normalized)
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

function sortableDate(value?: string | null): number {
  return value ? new Date(value).getTime() : 0
}

onMounted(() => {
  void refreshOverview()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <h1>Incident automation</h1>
        <p class="page-intro">
          Monitor logs, analyze incidents with repository context, and deliver findings to Slack and tickets.
        </p>
      </div>
      <div class="page-actions">
        <AppStatusPill :label="overviewStatusLabel" :tone="overviewTone" />
        <button
          class="button-secondary"
          type="button"
          :disabled="isRefreshing"
          @click="refreshOverview"
        >
          Refresh
        </button>
      </div>
    </header>

    <div v-if="setupState.error.value || incidentsState.error.value" class="alert-panel alert-panel--danger">
      <strong>Overview data is incomplete</strong>
      <span>{{ setupState.error.value?.message ?? incidentsState.error.value?.message }}</span>
    </div>

    <section class="overview-readiness-grid" aria-label="Workflow readiness">
      <article
        v-for="card in readinessCards"
        :key="card.label"
        class="data-card overview-status-card"
      >
        <div class="overview-card-heading">
          <span class="state-dot" :class="`state-dot--${card.tone}`" />
          <p class="metric-label">{{ card.label }}</p>
        </div>
        <p class="metric-value">{{ card.value }}</p>
        <p class="metric-note">{{ card.note }}</p>
      </article>
    </section>

    <section class="overview-main-grid">
      <article class="glass-panel overview-next-action">
        <div class="section-heading">
          <h2>Recommended next action</h2>
          <AppStatusPill :label="nextAction.tone === 'success' ? 'Ready' : 'Action needed'" :tone="nextAction.tone" />
        </div>
        <strong>{{ nextAction.label }}</strong>
        <p>{{ nextAction.description }}</p>
        <NuxtLink class="button-primary overview-action-link" :to="nextAction.to">
          Continue
        </NuxtLink>
      </article>

      <article class="glass-panel overview-snapshot-panel">
        <div class="section-heading">
          <h2>Incident Overview</h2>
          <AppStatusPill :label="`${incidents.length} total`" tone="neutral" />
        </div>
        <div class="overview-mini-grid">
          <div
            v-for="card in incidentSnapshotCards"
            :key="card.label"
            class="overview-mini-stat"
          >
            <p class="metric-label">{{ card.label }}</p>
            <strong>{{ card.value }}</strong>
            <span>{{ card.note }}</span>
          </div>
        </div>
      </article>
    </section>

    <section class="glass-panel">
      <div class="section-heading">
        <h2>Recent open incidents</h2>
        <NuxtLink class="button-secondary" to="/incidents">
          View all
        </NuxtLink>
      </div>

      <div class="overview-incident-list" role="table" aria-label="Recent open incidents">
        <div class="overview-incident-row overview-incident-row--head" role="row">
          <span role="columnheader">Incident</span>
          <span role="columnheader">Severity</span>
          <span role="columnheader">Status</span>
          <span role="columnheader">Delivery</span>
          <span role="columnheader">Last seen</span>
        </div>
        <div v-if="incidentsState.isPending.value && incidents.length === 0" class="empty-state-row">
          Loading recent open incidents.
        </div>
        <div v-else-if="incidents.length === 0" class="empty-state-row">
          No incidents detected yet. Run bounded detection after setup is ready.
        </div>
        <div v-else-if="recentOpenIncidents.length === 0" class="empty-state-row">
          No open incidents. Use Incident Queue to review resolved history.
        </div>
        <template v-else>
          <div
            v-for="incident in recentOpenIncidents"
            :key="incident.id"
            class="overview-incident-row"
            role="row"
          >
            <span class="incident-title-cell" role="cell">
              <NuxtLink :to="`/incidents/${incident.id}`">
                {{ incident.title }}
              </NuxtLink>
              <small>{{ incident.service_name }} / {{ incident.environment }}</small>
            </span>
            <span role="cell">
              <AppStatusPill :label="formatSeverityLabel(incident.severity)" :tone="severityTone(incident.severity)" />
            </span>
            <span role="cell">
              <AppStatusPill :label="formatStatusLabel(incident.status)" :tone="statusTone(incident.status)" />
            </span>
            <span role="cell">
              <AppStatusPill
                :label="formatStatusLabel(deliveryStatus(incident))"
                :tone="statusTone(deliveryStatus(incident))"
              />
            </span>
            <span role="cell">{{ formatDateTime(incident.last_seen_at ?? incident.updated_at) }}</span>
          </div>
        </template>
      </div>
    </section>

    <section class="glass-panel overview-flow-panel">
      <div class="section-heading">
        <h2>How incidents move through the system</h2>
      </div>
      <div class="overview-flow-steps">
        <div
          v-for="(step, index) in flowSteps"
          :key="step.label"
          class="overview-flow-step"
        >
          <span>{{ String(index + 1).padStart(2, '0') }}</span>
          <strong>{{ step.label }}</strong>
          <p>{{ step.note }}</p>
        </div>
      </div>
    </section>
  </section>
</template>
