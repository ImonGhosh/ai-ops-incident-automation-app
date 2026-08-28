import { computed, onMounted, ref } from 'vue'

const storageKey = 'aiops-development-mode-enabled'
const isEnabled = ref(false)
const isReady = ref(false)

function loadDevelopmentMode() {
  if (!import.meta.client || isReady.value) {
    return
  }

  isEnabled.value = window.localStorage.getItem(storageKey) === 'true'
  isReady.value = true
}

export function useDevelopmentMode() {
  onMounted(loadDevelopmentMode)

  function setDevelopmentMode(enabled: boolean) {
    isEnabled.value = enabled
    if (import.meta.client) {
      window.localStorage.setItem(storageKey, String(enabled))
    }
  }

  function toggleDevelopmentMode() {
    setDevelopmentMode(!isEnabled.value)
  }

  return {
    isDevelopmentModeEnabled: computed(() => isEnabled.value),
    isDevelopmentModeReady: computed(() => isReady.value),
    setDevelopmentMode,
    toggleDevelopmentMode
  }
}
