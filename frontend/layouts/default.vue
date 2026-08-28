<script setup lang="ts">
const route = useRoute()
const { isDevelopmentModeEnabled, toggleDevelopmentMode } = useDevelopmentMode()

const primaryNavItems = [
  { to: '/', label: 'Overview' },
  { to: '/setup', label: 'Setup & Readiness' },
  { to: '/repository', label: 'Code Repository' },
  { to: '/detection', label: 'Log Incident Detection' },
  { to: '/incidents', label: 'Incident Queue' },
  { to: '/metrics', label: 'Metrics Dashboard' }
]

const navItems = computed(() => {
  const items = [...primaryNavItems]
  if (isDevelopmentModeEnabled.value || route.path === '/development') {
    items.push({ to: '/development', label: 'Runtime Diagnostics' })
  }
  return items
})

const activeTitle = computed(() => {
  const active = navItems.value.find((item) => item.to === route.path)
  return active ? active.label : 'Dashboard'
})
</script>

<template>
  <div class="app-canvas">
    <div class="app-luminous-field" aria-hidden="true" />

    <div class="app-shell">
      <aside class="app-sidebar" aria-label="Primary navigation">
        <div class="brand-block">
          <div class="brand-mark">AI</div>
          <div>
            <p class="brand-title">Incident Automation</p>
            <p class="brand-subtitle">Operations control</p>
          </div>
        </div>

        <nav class="nav-list">
          <NuxtLink
            v-for="item in navItems"
            :key="item.to"
            :to="item.to"
            class="nav-link"
          >
            <span class="nav-label">{{ item.label }}</span>
          </NuxtLink>
        </nav>

        <div class="sidebar-footer">
          <span class="footer-dot" />
          <span>Background processing</span>
        </div>
      </aside>

      <main class="app-main">
        <header class="shell-topbar">
          <div>
            <p class="eyebrow">AI-Ops control plane</p>
            <h2>{{ activeTitle }}</h2>
          </div>
          <div class="shell-topbar-actions">
            <AppShellStatusStrip />
            <button
              class="button-secondary dev-mode-toggle"
              :class="{ 'dev-mode-toggle--active': isDevelopmentModeEnabled }"
              type="button"
              @click="toggleDevelopmentMode"
            >
              {{ isDevelopmentModeEnabled ? 'Dev Mode On' : 'Dev Mode' }}
            </button>
          </div>
        </header>

        <slot />
      </main>
    </div>
  </div>
</template>
