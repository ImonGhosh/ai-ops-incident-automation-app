<template>
  <section class="page-surface">
    <header class="page-header">
      <div>
        <p class="eyebrow">Overview</p>
        <h1>Local incident automation</h1>
      </div>
      <AppStatusPill label="Glass operations shell" tone="success" />
    </header>

    <div class="dashboard-grid dashboard-grid--four">
      <article class="data-card">
        <p class="metric-label">Setup</p>
        <p class="metric-value">6</p>
        <p class="metric-note">Readiness gates</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Workers</p>
        <p class="metric-value">4</p>
        <p class="metric-note">Terminal-driven lanes</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Pipeline</p>
        <p class="metric-value">5</p>
        <p class="metric-note">Detection to delivery stages</p>
      </article>
      <article class="data-card">
        <p class="metric-label">Runtime</p>
        <p class="metric-value">Local</p>
        <p class="metric-note">Queue simulation mode</p>
      </article>
    </div>

    <div class="glass-panel">
      <div class="section-heading">
        <h2>Workflow lanes</h2>
        <AppStatusPill label="Background automation" tone="neutral" />
      </div>
      <div class="workflow-lanes">
        <div class="workflow-lane">
          <span class="lane-index">01</span>
          <strong>Repository synced</strong>
          <span>Snapshot context</span>
        </div>
        <div class="workflow-lane">
          <span class="lane-index">02</span>
          <strong>Loki matched</strong>
          <span>Evidence captured</span>
        </div>
        <div class="workflow-lane">
          <span class="lane-index">03</span>
          <strong>Analysis queued</strong>
          <span>Agent runtime</span>
        </div>
        <div class="workflow-lane">
          <span class="lane-index">04</span>
          <strong>Delivery sent</strong>
          <span>Slack and ticket</span>
        </div>
      </div>
    </div>
  </section>
</template>
