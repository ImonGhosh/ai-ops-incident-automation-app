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

const deliveryTone = computed(() => {
  if (setupState.isError.value) {
    return 'danger'
  }
  if (setupState.isPending.value) {
    return 'warning'
  }
  return setupState.data.value?.readiness.delivery_ready ? 'success' : 'warning'
})

const deliveryLabel = computed(() => {
  if (setupState.isPending.value) {
    return 'Delivery checking'
  }
  if (setupState.isError.value) {
    return 'Delivery unknown'
  }
  return setupState.data.value?.readiness.delivery_ready ? 'Delivery ready' : 'Delivery pending'
})

const processingTone = computed(() => {
  if (setupState.isError.value) {
    return 'danger'
  }
  if (setupState.isPending.value) {
    return 'warning'
  }
  return setupState.data.value?.readiness.analysis_ready ? 'success' : 'warning'
})

const processingLabel = computed(() => {
  if (setupState.isPending.value) {
    return 'Processing checking'
  }
  if (setupState.isError.value) {
    return 'Processing unknown'
  }
  return setupState.data.value?.readiness.analysis_ready
    ? 'Processing ready'
    : 'Processing pending'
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
      <AppStatusPill :label="processingLabel" :tone="processingTone" />
      <AppStatusPill :label="deliveryLabel" :tone="deliveryTone" />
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
