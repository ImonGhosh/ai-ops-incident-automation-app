<script setup lang="ts">
type StatusTone = 'neutral' | 'success' | 'warning' | 'danger'

defineProps<{
  label: string
  tone?: StatusTone
}>()
</script>

<template>
  <span class="status-pill" :class="`status-pill--${tone ?? 'neutral'}`">
    {{ label }}
  </span>
</template>
