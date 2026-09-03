<script setup lang="ts">
const route = useRoute()
const { isDevelopmentModeEnabled, toggleDevelopmentMode } = useDevelopmentMode()

const primaryNavItems = [
  {
    to: '/',
    label: 'Overview',
    description: 'Readiness, incidents, and delivery health'
  },
  {
    to: '/setup',
    label: 'Setup & Readiness',
    description: 'Connections and workflow prerequisites'
  },
  {
    to: '/repository',
    label: 'Code Repository',
    description: 'Repository sync and snapshot state'
  },
  {
    to: '/detection',
    label: 'Log Incident Detection',
    description: 'Bounded Loki detection controls'
  },
  {
    to: '/incidents',
    label: 'Incident Queue',
    description: 'Triage, analysis, and delivery state'
  },
  {
    to: '/metrics',
    label: 'Metrics Dashboard',
    description: 'Incident and delivery outcomes'
  }
]

const navItems = computed(() => {
  const items = [...primaryNavItems]
  if (isDevelopmentModeEnabled.value || route.path === '/development') {
    items.push({
      to: '/development',
      label: 'Runtime Diagnostics',
      description: 'Backend modes and local diagnostics'
    })
  }
  return items
})

const activePage = computed(() => {
  const active = navItems.value.find((item) => {
    if (item.to === '/') {
      return route.path === '/'
    }
    return route.path === item.to || route.path.startsWith(`${item.to}/`)
  })
  return active ?? primaryNavItems[0]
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
          <button
            class="sidebar-dev-toggle"
            :class="{ 'sidebar-dev-toggle--active': isDevelopmentModeEnabled }"
            type="button"
            :aria-pressed="isDevelopmentModeEnabled"
            @click="toggleDevelopmentMode"
          >
            <span>Dev Mode</span>
            <strong>{{ isDevelopmentModeEnabled ? 'On' : 'Off' }}</strong>
          </button>
        </div>
      </aside>

      <main class="app-main">
        <header class="shell-topbar">
          <div class="shell-page-heading">
            <h2>{{ activePage.label }}</h2>
            <p>{{ activePage.description }}</p>
          </div>
          <div class="shell-topbar-actions">
            <AppShellStatusStrip />
          </div>
        </header>

        <slot />
      </main>
    </div>
  </div>
</template>
