<script setup lang="ts">
import { computed, onMounted } from 'vue'
import type { HealthResponse, SetupStatusResponse } from '~/types/api'

const backend = useBackendApi()
const healthState = useClientAsyncState<HealthResponse>()
const setupState = useClientAsyncState<SetupStatusResponse>()

const backendTone = computed(() => {
  if (healthState.isError.value) {
    return 'danger'
  }
  return healthState.data.value?.status === 'ok' ? 'success' : 'warning'
})

const backendLabel = computed(() => {
  if (healthState.isPending.value) {
    return 'System checking'
  }
  if (healthState.isError.value) {
    return 'System offline'
  }
  return healthState.data.value?.status === 'ok' ? 'System live' : 'System unknown'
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

const isRefreshing = computed(
  () =>
    healthState.isPending.value ||
    setupState.isPending.value
)

async function refreshStatus() {
  await Promise.all([
    healthState.execute(() => backend.getHealth()),
    setupState.execute(() => backend.getSetupStatus())
  ])
}

onMounted(() => {
  void refreshStatus()
})
</script>

<template>
  <section class="shell-status-strip" aria-label="System status">
    <div class="status-cluster">
      <AppStatusPill :label="backendLabel" :tone="backendTone" />
      <AppStatusPill :label="workflowLabel" :tone="workflowTone" />
    </div>

    <button
      class="icon-action status-refresh-button"
      type="button"
      aria-label="Refresh status"
      :disabled="isRefreshing"
      @click="refreshStatus"
    >
      <svg
        aria-hidden="true"
        class="status-refresh-icon"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="M21 12a9 9 0 0 1-15.5 6.2" />
        <path d="M3 12A9 9 0 0 1 18.5 5.8" />
        <path d="M18 2v4h4" />
        <path d="M6 22v-4H2" />
      </svg>
    </button>
  </section>
</template>
