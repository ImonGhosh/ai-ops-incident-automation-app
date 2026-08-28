<script setup lang="ts">
import { computed, onMounted } from 'vue'
import type { HealthResponse, RuntimeStatusResponse, SetupStatusResponse } from '~/types/api'

const backend = useBackendApi()
const healthState = useClientAsyncState<HealthResponse>()
const runtimeState = useClientAsyncState<RuntimeStatusResponse>()
const setupState = useClientAsyncState<SetupStatusResponse>()

const backendTone = computed(() => {
  if (healthState.isError.value) {
    return 'danger'
  }
  return healthState.data.value?.status === 'ok' ? 'success' : 'warning'
})

const backendLabel = computed(() => {
  if (healthState.isPending.value) {
    return 'Backend checking'
  }
  if (healthState.isError.value) {
    return 'Backend offline'
  }
  return healthState.data.value?.status === 'ok' ? 'Backend live' : 'Backend unknown'
})

const workflowTone = computed(() => {
  if (!setupState.data.value) {
    return setupState.isError.value ? 'danger' : 'warning'
  }
  return setupState.data.value.readiness.full_workflow_ready ? 'success' : 'warning'
})

const workflowLabel = computed(() => {
  if (setupState.isPending.value) {
    return 'Workflow checking'
  }
  if (setupState.isError.value) {
    return 'Workflow unavailable'
  }
  return setupState.data.value?.readiness.full_workflow_ready
    ? 'Workflow ready'
    : 'Workflow pending'
})

const runtime = computed(() => runtimeState.data.value)
const isRefreshing = computed(
  () =>
    healthState.isPending.value ||
    runtimeState.isPending.value ||
    setupState.isPending.value
)

async function refreshStatus() {
  await Promise.all([
    healthState.execute(() => backend.getHealth()),
    runtimeState.execute(() => backend.getRuntimeStatus()),
    setupState.execute(() => backend.getSetupStatus())
  ])
}

onMounted(() => {
  void refreshStatus()
})
</script>

<template>
  <section class="shell-status-strip" aria-label="Runtime status">
    <div class="status-cluster">
      <AppStatusPill :label="backendLabel" :tone="backendTone" />
      <AppStatusPill :label="workflowLabel" :tone="workflowTone" />
      <AppStatusPill
        :label="runtime?.runtime_profile ?? 'Runtime local-dev'"
        tone="neutral"
      />
      <AppStatusPill :label="`Queue ${runtime?.queue_mode ?? 'local'}`" tone="neutral" />
      <AppStatusPill :label="`Agent ${runtime?.agent_runtime ?? 'local'}`" tone="neutral" />
      <AppStatusPill
        :label="`Slack ${runtime?.slack_delivery_mode ?? 'fake'}`"
        :tone="runtime?.slack_configured ? 'success' : 'warning'"
      />
      <AppStatusPill
        :label="`Ticket ${runtime?.ticket_delivery_mode ?? 'fake'}`"
        :tone="runtime?.ticket_configured ? 'success' : 'warning'"
      />
    </div>

    <button
      class="icon-action"
      type="button"
      aria-label="Refresh status"
      :disabled="isRefreshing"
      @click="refreshStatus"
    >
      R
    </button>
  </section>
</template>
