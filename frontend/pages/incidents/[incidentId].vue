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
  return incident.value?.status ?? 'Incident detail'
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

const metadataItems = computed(() => {
  const current = incident.value
  return [
    ['Incident ID', current?.id ?? incidentId.value],
    ['Service', current?.service_name ?? 'Not available'],
    ['Environment', current?.environment ?? 'Not available'],
    ['Severity', current?.severity ?? 'Not available'],
    ['Status', current?.status ?? 'Not available'],
    ['Occurrences', String(current?.occurrence_count ?? 0)],
    ['First seen', formatDateTime(current?.first_seen_at)],
    ['Last seen', formatDateTime(current?.last_seen_at)]
  ]
})

const sourceItems = computed(() => {
  const current = incident.value
  return [
    ['Fingerprint', current?.fingerprint ?? 'Not available'],
    ['Repository connection', current?.repository_connection_id ?? 'Not linked'],
    ['Log connection', current?.source_log_connection_id ?? 'Not linked'],
    ['Created', formatDateTime(current?.created_at)],
    ['Updated', formatDateTime(current?.updated_at)]
  ]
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

const deliverySummaryItems = computed(() => {
  const state = incident.value?.delivery_state
  return [
    ['Overall status', state?.overall_status ?? 'not_started'],
    ['Slack status', state?.slack?.status ?? 'not_started'],
    ['Ticket status', state?.ticket?.status ?? 'not_started'],
    ['Incident ID', state?.incident_id ?? incidentId.value]
  ]
})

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
const incidentWorkflowItems = computed(() => {
  const status = incident.value?.status ?? 'not_started'
  const delivery = incident.value?.delivery_state?.overall_status ?? 'not_started'
  return [
    {
      label: 'Queued',
      value: status === 'queued' ? 'Active' : 'Clear',
      tone: status === 'queued' ? 'warning' : 'neutral'
    },
    {
      label: 'Running',
      value: status === 'analyzing' || isActionRunning.value ? 'Active' : 'Idle',
      tone: status === 'analyzing' || isActionRunning.value ? 'warning' : 'neutral'
    },
    {
      label: 'Failed',
      value: status === 'failed' || delivery === 'failed' || hasDeliveryErrors.value ? 'Needs review' : 'Clear',
      tone: status === 'failed' || delivery === 'failed' || hasDeliveryErrors.value ? 'danger' : 'neutral'
    },
    {
      label: 'Completed',
      value: analysis.value || delivery === 'sent' ? 'Available' : 'Pending',
      tone: analysis.value || delivery === 'sent' ? 'success' : 'neutral'
    }
  ]
})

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
          <p class="metric-value">{{ incident.severity }}</p>
          <p class="metric-note">Current incident impact</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Status</p>
          <p class="metric-value">{{ incident.status }}</p>
          <p class="metric-note">Analysis lifecycle</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Occurrences</p>
          <p class="metric-value">{{ incident.occurrence_count }}</p>
          <p class="metric-note">Deduplicated count</p>
        </article>
        <article class="data-card">
          <p class="metric-label">Delivery</p>
          <p class="metric-value">{{ incident.delivery_state?.overall_status ?? 'not_started' }}</p>
          <p class="metric-note">Slack and ticket state</p>
        </article>
      </div>

      <div class="workflow-state-strip">
        <div
          v-for="item in incidentWorkflowItems"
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

      <div class="setup-grid">
        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Incident metadata</h2>
            <AppStatusPill :label="incident.severity" :tone="severityTone(incident.severity)" />
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in metadataItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Source references</h2>
            <AppStatusPill :label="incident.status" :tone="statusTone(incident.status)" />
          </div>
          <div class="detail-list">
            <div v-for="[label, value] in sourceItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </div>
        </article>
      </div>

      <article class="glass-panel">
        <div class="section-heading">
          <h2>Summary</h2>
          <AppStatusPill label="Detection metadata" tone="neutral" />
        </div>
        <p class="detail-copy">{{ incident.summary ?? 'No summary has been recorded yet.' }}</p>
      </article>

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
              <div>
                <span>Analysis</span>
                <strong>{{ analyzeButtonLabel }}</strong>
              </div>
              <AppStatusPill
                :label="analyzeActionState.isPending.value ? 'running' : latestAnalyzeResult?.status ?? 'ready'"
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
              <span>Last job</span>
              <strong>{{ latestAnalyzeResult?.job_id ?? 'No manual run' }}</strong>
            </div>
          </section>

          <section class="manual-action-card">
            <div class="manual-action-heading">
              <div>
                <span>Delivery</span>
                <strong>{{ deliverButtonLabel }}</strong>
              </div>
              <AppStatusPill
                :label="deliverActionState.isPending.value ? 'running' : latestDeliverResult?.status ?? 'ready'"
                :tone="deliverActionState.isPending.value ? 'warning' : statusTone(latestDeliverResult?.status)"
              />
            </div>

            <div class="toggle-row">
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
                {{ latestDeliverResult ? `${latestDeliverResult.deliveries.length} delivery records` : 'No manual run' }}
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
            <AppStatusPill :label="analysis.severity" :tone="severityTone(analysis.severity)" />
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
              <AppStatusPill :label="evidence.type" tone="neutral" />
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
          <p class="analysis-preview">{{ analysis.slack_message }}</p>
        </article>

        <article class="glass-panel setup-panel">
          <div class="section-heading">
            <h2>Ticket preview</h2>
            <AppStatusPill label="Detailed record" tone="neutral" />
          </div>
          <div class="analysis-ticket">
            <strong>{{ analysis.ticket_title }}</strong>
            <p>{{ analysis.ticket_body }}</p>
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
              :label="incident.delivery_state?.overall_status ?? 'not_started'"
              :tone="statusTone(incident.delivery_state?.overall_status)"
            />
          </div>
        </div>

        <div class="delivery-detail-layout">
          <section class="detail-list">
            <div v-for="[label, value] in deliverySummaryItems" :key="label" class="detail-row">
              <span>{{ label }}</span>
              <strong>{{ value }}</strong>
            </div>
          </section>

          <section class="delivery-state-grid">
            <div
              v-for="item in deliveryItems"
              :key="item.label"
              class="delivery-state-card delivery-state-card--detailed"
            >
              <div class="delivery-card-header">
                <span>{{ item.label }}</span>
                <AppStatusPill :label="item.status" :tone="statusTone(item.status)" />
              </div>
              <div class="delivery-card-detail">
                <span>Target</span>
                <strong>{{ item.target }}</strong>
              </div>
              <div class="delivery-card-detail">
                <span>External link</span>
                <a v-if="item.url" :href="item.url" target="_blank" rel="noreferrer">
                  Open {{ item.label }}
                </a>
                <strong v-else>No external link</strong>
              </div>
              <div
                class="delivery-card-detail"
                :class="{ 'delivery-card-detail--error': item.error }"
              >
                <span>Error</span>
                <strong>{{ item.error ?? 'None' }}</strong>
              </div>
            </div>
          </section>
        </div>

        <div v-if="!incident.delivery_state" class="empty-state-row delivery-empty-state">
          Delivery has not been attempted for this incident.
        </div>
        <div v-else-if="!hasDeliveryErrors" class="delivery-success-note">
          <span class="state-dot" :class="`state-dot--${statusTone(incident.delivery_state.overall_status)}`" />
          <strong>No delivery errors recorded on the incident response.</strong>
        </div>
        <div v-else class="delivery-error-list">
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
