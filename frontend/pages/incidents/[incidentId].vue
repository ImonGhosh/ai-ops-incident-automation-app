<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type {
  IncidentAnalysisOutput,
  IncidentAnalysisTriggerResponse,
  IncidentDeliveryResponse,
  IncidentResponse
} from '~/types/api'

type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

type DeliveryChannelSummary = {
  label: string
  status: string
  target: string
  url: string | null
  error: string | null
}

const route = useRoute()
const backend = useBackendApi()
const incidentState = useClientAsyncState<IncidentResponse>()
const analysisState = useClientAsyncState<IncidentAnalysisOutput>()
const analyzeActionState = useClientAsyncState<IncidentAnalysisTriggerResponse>()
const deliverActionState = useClientAsyncState<IncidentDeliveryResponse>()
const deliverSlack = ref(true)
const deliverTicket = ref(true)
const forceDeliveryRetry = ref(false)

const incidentId = computed(() => String(route.params.incidentId ?? ''))
const incident = computed(() => incidentState.data.value)
const analysis = computed(() => analysisState.data.value)

const pageTone = computed<StatusTone>(() => {
  if (incidentState.isError.value) {
    return 'danger'
  }
  if (incidentState.isPending.value) {
    return 'warning'
  }
  return incident.value ? statusTone(incident.value.status) : 'neutral'
})

const pageStatusLabel = computed(() => {
  if (incidentState.isPending.value || analysisState.isPending.value) {
    return 'Loading incident'
  }
  if (incidentState.isError.value) {
    return 'Incident unavailable'
  }
  return incident.value ? formatStatusLabel(incident.value.status) : 'Incident detail'
})

const confidenceLabel = computed(() => {
  if (!analysis.value) {
    return 'No analysis'
  }
  return `${Math.round(analysis.value.confidence * 100)}%`
})

const analysisTone = computed<StatusTone>(() => {
  if (analysisState.isPending.value) {
    return 'warning'
  }
  if (analysis.value) {
    return analysis.value.confidence >= 0.7 ? 'success' : 'warning'
  }
  return analysisState.isError.value ? 'warning' : 'neutral'
})

const deliveryItems = computed<DeliveryChannelSummary[]>(() => {
  const state = incident.value?.delivery_state
  return [
    {
      label: 'Slack',
      status: state?.slack?.status ?? 'not_started',
      target: state?.slack?.target ?? 'No Slack target recorded',
      url: state?.slack?.external_url ?? null,
      error: state?.slack?.error_message ?? null
    },
    {
      label: 'Ticket',
      status: state?.ticket?.status ?? 'not_started',
      target: state?.ticket?.target ?? 'No ticket target recorded',
      url: state?.ticket?.external_url ?? null,
      error: state?.ticket?.error_message ?? null
    }
  ]
})

const deliveryOverallStatus = computed(() =>
  incident.value?.delivery_state?.overall_status ?? 'not_started'
)

const hasDeliveryErrors = computed(() =>
  deliveryItems.value.some((item) => Boolean(item.error))
)
const isActionRunning = computed(
  () => analyzeActionState.isPending.value || deliverActionState.isPending.value
)
const canAnalyze = computed(
  () => Boolean(incidentId.value) && !incidentState.isPending.value && !isActionRunning.value
)
const canDeliver = computed(
  () =>
    Boolean(incidentId.value) &&
    Boolean(analysis.value) &&
    (deliverSlack.value || deliverTicket.value) &&
    !isActionRunning.value
)
const analyzeButtonLabel = computed(() => (analysis.value ? 'Retry analysis' : 'Analyze'))
const deliverButtonLabel = computed(() =>
  forceDeliveryRetry.value ? 'Retry delivery' : 'Deliver'
)
const latestAnalyzeResult = computed(() => analyzeActionState.data.value)
const latestDeliverResult = computed(() => deliverActionState.data.value)

async function refreshIncident() {
  if (!incidentId.value) {
    return
  }
  await Promise.all([
    incidentState.execute(() => backend.getIncident(incidentId.value)),
    analysisState.execute(() => backend.getIncidentAnalysis(incidentId.value))
  ])
}

async function runAnalysis() {
  if (!canAnalyze.value) {
    return
  }

  const result = await analyzeActionState.execute(() =>
    backend.analyzeIncident(incidentId.value)
  )
  if (!result) {
    return
  }

  analysisState.data.value = result.analysis
  await incidentState.execute(() => backend.getIncident(incidentId.value))
}

async function runDelivery() {
  if (!canDeliver.value) {
    return
  }

  const result = await deliverActionState.execute(() =>
    backend.deliverIncident(incidentId.value, {
      deliver_slack: deliverSlack.value,
      deliver_ticket: deliverTicket.value,
      force_retry: forceDeliveryRetry.value
    })
  )
  if (!result) {
    return
  }

  if (incidentState.data.value) {
    incidentState.data.value = {
      ...incidentState.data.value,
      delivery_state: result.delivery_state
    }
  }
  await incidentState.execute(() => backend.getIncident(incidentId.value))
}

function statusTone(status?: string | null): StatusTone {
  const normalized = status?.trim().toLowerCase()
  if (!normalized || normalized === 'not_started') {
    return 'neutral'
  }
  if (['completed', 'analysis_completed', 'notified', 'sent'].includes(normalized)) {
    return 'success'
  }
  if (['failed', 'cancelled'].includes(normalized)) {
    return 'danger'
  }
  return 'warning'
}

function severityTone(severity?: string | null): StatusTone {
  const normalized = severity?.trim().toLowerCase()
  if (normalized === 'critical' || normalized === 'high') {
    return 'danger'
  }
  if (normalized === 'medium') {
    return 'warning'
  }
  if (normalized === 'low') {
    return 'success'
  }
  return 'neutral'
}

function formatStatusLabel(value?: string | null): string {
  if (!value) {
    return 'Not Available'
  }
  const normalized = value.trim().toLowerCase()
  const labels: Record<string, string> = {
    analysis_completed: 'Analysis Complete',
    analyzing: 'Analyzing',
    cancelled: 'Cancelled',
    completed: 'Completed',
    failed: 'Failed',
    new: 'New',
    notified: 'Notified',
    not_started: 'Not Delivered',
    queued: 'Queued',
    running: 'Running',
    sent: 'Sent',
    skipped: 'Skipped'
  }
  return labels[normalized] ?? titleCase(normalized.replaceAll('_', ' '))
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

function titleCase(value: string): string {
  return value.replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function previewBlocks(value?: string | null): string[] {
  return (value ?? '')
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter(Boolean)
}

function formatDateTime(value?: string | null): string {
  if (!value) {
    return 'Not available'
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short'
  }).format(new Date(value))
}

onMounted(() => {
  void refreshIncident()
})
</script>

<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <p class="eyebrow">Incident detail</p>
        <h1>{{ incident?.title ?? 'Incident' }}</h1>
      </div>
      <div class="page-actions">
        <NuxtLink class="button-secondary" to="/incidents">Back to list</NuxtLink>
        <AppStatusPill :label="pageStatusLabel" :tone="pageTone" />
        <button
          class="button-secondary"
          type="button"
          :disabled="incidentState.isPending.value || analysisState.isPending.value || isActionRunning"
          @click="refreshIncident"
        >
          Refresh
        </button>
      </div>
    </header>

    <div v-if="incidentState.error.value" class="alert-panel alert-panel--danger">
      <strong>Incident request failed</strong>
      <span>{{ incidentState.error.value.message }}</span>
    </div>

    <div v-if="incidentState.isPending.value && !incident" class="glass-panel">
      <div class="empty-state-row">Loading incident metadata.</div>
    </div>

    <template v-else-if="incident">
      <div class="dashboard-grid dashboard-grid--four">
        <article class="data-card">
          <p class="metric-label">Severity</p>
          <p class="metric-value">{{ formatSeverityLabel(incident.severity) }}</p>
          <p class="metric-note">Current incident impact</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Status</p>
          <p class="metric-value">{{ formatStatusLabel(incident.status) }}</p>
          <p class="metric-note">Analysis lifecycle</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Occurrences</p>
          <p class="metric-value">{{ incident.occurrence_count }}</p>
          <p class="metric-note">Deduplicated count</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Delivery</p>
          <p class="metric-value">{{ formatStatusLabel(deliveryOverallStatus) }}</p>
          <p class="metric-note">Slack and ticket state</p>
        </article>
      </div>

      <article class="glass-panel">
        <div class="section-heading">
          <h2>Manual controls</h2>
          <AppStatusPill label="On demand" tone="neutral" />
        </div>

        <div
          v-if="analyzeActionState.error.value || deliverActionState.error.value"
          class="manual-action-errors"
        >
          <div v-if="analyzeActionState.error.value" class="inline-error">
            Analysis: {{ analyzeActionState.error.value.message }}
          </div>
          <div v-if="deliverActionState.error.value" class="inline-error">
            Delivery: {{ deliverActionState.error.value.message }}
          </div>
        </div>

        <div class="manual-action-grid">
          <section class="manual-action-card">
            <div class="manual-action-heading">
              <div class="manual-action-title">
                <strong>{{ analyzeButtonLabel }}</strong>
              </div>
              <AppStatusPill
                v-if="analyzeActionState.isPending.value || latestAnalyzeResult"
                :label="analyzeActionState.isPending.value ? 'Running' : formatStatusLabel(latestAnalyzeResult?.status)"
                :tone="analyzeActionState.isPending.value ? 'warning' : statusTone(latestAnalyzeResult?.status)"
              />
            </div>
            <button
              class="button-primary"
              type="button"
              :disabled="!canAnalyze"
              @click="runAnalysis"
            >
              {{ analyzeActionState.isPending.value ? 'Analyzing' : analyzeButtonLabel }}
            </button>
            <div class="manual-action-status">
              <span>Last run</span>
              <strong>{{ latestAnalyzeResult ? formatStatusLabel(latestAnalyzeResult.status) : 'No manual run' }}</strong>
            </div>
          </section>

          <section class="manual-action-card">
            <div class="manual-action-heading manual-action-heading--delivery">
              <div class="manual-action-title">
                <strong>Deliver</strong>
              </div>
              <div class="toggle-row manual-delivery-options">
                <label class="toggle-option">
                  <input v-model="deliverSlack" type="checkbox">
                  <span>Slack</span>
                </label>
                <label class="toggle-option">
                  <input v-model="deliverTicket" type="checkbox">
                  <span>Ticket</span>
                </label>
                <label class="toggle-option">
                  <input v-model="forceDeliveryRetry" type="checkbox">
                  <span>Force retry</span>
                </label>
              </div>
            </div>

            <button
              class="button-primary"
              type="button"
              :disabled="!canDeliver"
              @click="runDelivery"
            >
              {{ deliverActionState.isPending.value ? 'Delivering' : deliverButtonLabel }}
            </button>
            <div class="manual-action-status">
              <span>Last result</span>
              <strong>
                {{ latestDeliverResult ? formatStatusLabel(latestDeliverResult.status) : 'No manual run' }}
              </strong>
            </div>
          </section>
        </div>
      </article>

      <article class="glass-panel">
        <div class="section-heading">
          <h2>Analysis</h2>
          <AppStatusPill
            :label="analysis ? confidenceLabel : analysisState.isPending.value ? 'Loading analysis' : 'Not available'"
            :tone="analysisTone"
          />
        </div>

        <div v-if="analysisState.isPending.value && !analysis" class="empty-state-row">
          Loading incident analysis.
        </div>
        <div v-else-if="analysisState.error.value && !analysis" class="empty-state-row">
          {{ analysisState.error.value.message }}
        </div>
        <div v-else-if="!analysis" class="empty-state-row">
          Analysis has not completed for this incident yet.
        </div>
        <div v-else-if="analysis" class="analysis-layout">
          <section class="analysis-primary">
            <div class="analysis-block">
              <span>Summary</span>
              <p>{{ analysis.summary }}</p>
            </div>
            <div class="analysis-block">
              <span>Suspected root cause</span>
              <p>{{ analysis.suspected_root_cause }}</p>
            </div>
          </section>

          <aside class="analysis-score-card">
            <span>Confidence</span>
            <strong>{{ confidenceLabel }}</strong>
            <AppStatusPill :label="formatSeverityLabel(analysis.severity)" :tone="severityTone(analysis.severity)" />
          </aside>
        </div>
      </article>

      <div v-if="analysis" class="setup-grid">
        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Evidence</h2>
            <AppStatusPill :label="String(analysis.evidence.length)" tone="neutral" />
          </div>
          <div class="analysis-list">
            <div
              v-for="evidence in analysis.evidence"
              :key="`${evidence.type}-${evidence.source}-${evidence.detail}`"
              class="analysis-list-row"
            >
              <AppStatusPill :label="formatStatusLabel(evidence.type)" tone="neutral" />
              <div>
                <strong>{{ evidence.source }}</strong>
                <span>{{ evidence.detail }}</span>
              </div>
            </div>
          </div>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Recommended actions</h2>
            <AppStatusPill :label="String(analysis.recommended_actions.length)" tone="neutral" />
          </div>
          <ol class="analysis-action-list">
            <li v-for="action in analysis.recommended_actions" :key="action">
              {{ action }}
            </li>
          </ol>
        </article>
      </div>

      <div v-if="analysis" class="setup-grid">
        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Slack preview</h2>
            <AppStatusPill label="Message" tone="neutral" />
          </div>
          <div class="analysis-preview">
            <p v-for="block in previewBlocks(analysis.slack_message)" :key="block">
              {{ block }}
            </p>
          </div>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Ticket preview</h2>
            <AppStatusPill label="Detailed record" tone="neutral" />
          </div>
          <div class="analysis-ticket">
            <strong>{{ analysis.ticket_title }}</strong>
            <p v-for="block in previewBlocks(analysis.ticket_body)" :key="block">
              {{ block }}
            </p>
          </div>
        </article>
      </div>

      <article class="glass-panel">
        <div class="section-heading">
          <h2>Delivery state</h2>
          <div class="section-actions">
            <AppStatusPill
              v-if="hasDeliveryErrors"
              label="Delivery errors"
              tone="danger"
            />
            <AppStatusPill
              :label="formatStatusLabel(deliveryOverallStatus)"
              :tone="statusTone(deliveryOverallStatus)"
            />
          </div>
        </div>

        <div v-if="incident.delivery_state" class="delivery-state-grid delivery-state-grid--compact">
            <div
              v-for="item in deliveryItems"
              :key="item.label"
              class="delivery-state-card"
            >
              <div class="delivery-card-header">
                <span>{{ item.label }}</span>
                <AppStatusPill :label="formatStatusLabel(item.status)" :tone="statusTone(item.status)" />
              </div>
              <div class="delivery-card-detail">
                <span>Target</span>
                <strong>{{ item.target }}</strong>
              </div>
              <div class="delivery-card-detail">
                <span>External link</span>
                <a v-if="item.url" :href="item.url" target="_blank" rel="noreferrer">
                  Open {{ item.label }}
                  <svg class="external-link-icon" viewBox="0 0 16 16" aria-hidden="true">
                    <path d="M10 2h4v4h-1.4V4.4L7.2 9.8l-1-1 5.4-5.4H10V2Z" />
                    <path d="M3.5 3.5h4V5h-3v6.5H11v-3h1.5v4.5h-9.5V3.5Z" />
                  </svg>
                </a>
                <strong v-else>No external link</strong>
              </div>
              <div
                v-if="item.error"
                class="delivery-card-detail"
                :class="{ 'delivery-card-detail--error': item.error }"
              >
                <span>Error</span>
                <strong>{{ item.error }}</strong>
              </div>
            </div>
        </div>

        <div v-if="!incident.delivery_state" class="empty-state-row delivery-empty-state">
          Delivery has not been attempted for this incident.
        </div>
        <div v-else-if="hasDeliveryErrors" class="delivery-error-list">
          <div
            v-for="item in deliveryItems.filter((deliveryItem) => deliveryItem.error)"
            :key="`${item.label}-${item.error}`"
            class="inline-error"
          >
            {{ item.label }}: {{ item.error }}
          </div>
        </div>
      </article>
    </template>
  </section>
</template>
