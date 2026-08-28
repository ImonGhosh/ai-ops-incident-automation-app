<script setup lang="ts">
const route = useRoute()

const navItems = [
  { to: '/', label: 'Overview', section: 'Dashboard' },
  { to: '/setup', label: 'Setup', section: 'Readiness' },
  { to: '/repository', label: 'Repository', section: 'Snapshots' },
  { to: '/detection', label: 'Detection', section: 'Loki' },
  { to: '/incidents', label: 'Incidents', section: 'Queue' },
  { to: '/metrics', label: 'Metrics', section: 'Pulse' }
]

const activeTitle = computed(() => {
  const active = navItems.find((item) => item.to === route.path)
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
            <p class="brand-subtitle">Local operations</p>
          </div>
        </div>

        <nav class="nav-list">
          <NuxtLink
            v-for="item in navItems"
            :key="item.to"
            :to="item.to"
            class="nav-link"
          >
            <span class="nav-section">{{ item.section }}</span>
            <span class="nav-label">{{ item.label }}</span>
          </NuxtLink>
        </nav>

        <div class="sidebar-footer">
          <span class="footer-dot" />
          <span>Phase 8 local runtime</span>
        </div>
      </aside>

      <main class="app-main">
        <header class="shell-topbar">
          <div>
            <p class="eyebrow">AI-Ops control plane</p>
            <h2>{{ activeTitle }}</h2>
          </div>
          <AppShellStatusStrip />
        </header>

        <slot />
      </main>
    </div>
  </div>
</template>
