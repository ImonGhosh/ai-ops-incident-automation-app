---
version: alpha
name: Incident Glass Operations
description: Frosted-glass enterprise dashboard design system for the AI-Ops Incident Automation Nuxt UI.
colors:
  ink: "#101417"
  ink-muted: "#4D5961"
  surface-glass: "rgba(255, 255, 255, 0.66)"
  surface-glass-strong: "rgba(255, 255, 255, 0.82)"
  surface-dark: "#151A1F"
  canvas: "#EEF3F2"
  canvas-warm: "#F7F1DE"
  border-glass: "rgba(255, 255, 255, 0.72)"
  border-muted: "rgba(16, 20, 23, 0.12)"
  accent-energy: "#FFD936"
  accent-orange: "#FF7A1A"
  accent-green: "#22A566"
  accent-blue: "#2478D4"
  severity-critical: "#E23B3B"
  severity-high: "#FF7A1A"
  severity-medium: "#FFD936"
  severity-low: "#22A566"
  status-running: "#2478D4"
  status-success: "#22A566"
  status-warning: "#FFB020"
  status-failed: "#E23B3B"
typography:
  display:
    fontFamily: Inter, ui-sans-serif, system-ui, sans-serif
    fontSize: 34px
    fontWeight: 500
    lineHeight: 1.08
    letterSpacing: 0
  headline:
    fontFamily: Inter, ui-sans-serif, system-ui, sans-serif
    fontSize: 24px
    fontWeight: 500
    lineHeight: 1.18
    letterSpacing: 0
  title:
    fontFamily: Inter, ui-sans-serif, system-ui, sans-serif
    fontSize: 17px
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: 0
  body:
    fontFamily: Inter, ui-sans-serif, system-ui, sans-serif
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: 0
  body-small:
    fontFamily: Inter, ui-sans-serif, system-ui, sans-serif
    fontSize: 12px
    fontWeight: 400
    lineHeight: 1.45
    letterSpacing: 0
  data:
    fontFamily: "IBM Plex Mono", "SFMono-Regular", Consolas, monospace
    fontSize: 22px
    fontWeight: 500
    lineHeight: 1.1
    letterSpacing: 0
  label:
    fontFamily: Inter, ui-sans-serif, system-ui, sans-serif
    fontSize: 11px
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: 0
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
  page-gutter: 24px
  panel-padding: 16px
  table-row: 44px
rounded:
  xs: 4px
  sm: 6px
  md: 8px
  lg: 12px
  full: 9999px
components:
  app-shell:
    backgroundColor: "{colors.canvas}"
    textColor: "{colors.ink}"
    padding: "{spacing.page-gutter}"
  glass-panel:
    backgroundColor: "{colors.surface-glass}"
    borderColor: "{colors.border-glass}"
    rounded: "{rounded.lg}"
    padding: "{spacing.panel-padding}"
  data-card:
    backgroundColor: "{colors.surface-glass-strong}"
    borderColor: "{colors.border-muted}"
    rounded: "{rounded.md}"
    padding: "{spacing.lg}"
  button-primary:
    backgroundColor: "{colors.accent-energy}"
    textColor: "{colors.ink}"
    rounded: "{rounded.full}"
    padding: 10px 14px
  button-secondary:
    backgroundColor: "{colors.surface-glass-strong}"
    textColor: "{colors.ink}"
    rounded: "{rounded.full}"
    padding: 10px 14px
  status-pill:
    backgroundColor: "{colors.surface-glass-strong}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.full}"
    padding: 5px 8px
---

# AI-Ops Incident Automation Design

## Overview

The dashboard should feel like a premium AI operations control room: dense, current, and visually distinctive without becoming decorative. The stylistic anchor is frosted operational glass over a luminous blurred environment, paired with sharp data density, compact controls, and high-contrast incident state.

This is not a landing page style. The first screen should always behave like a working dashboard with setup readiness, runtime state, incident flow, and delivery progress visible. The mood is sophisticated and enterprise-grade: calm enough for repeated operations work, vivid enough that the product does not look generic.

## Colors

The palette combines cool glass neutrals with warm automation energy and clear operational status colors.

- **Ink (#101417):** Primary text and icon color. Use for readable labels, table content, and headings.
- **Muted Ink (#4D5961):** Secondary metadata, helper text, and subdued labels.
- **Glass Surface (rgba(255, 255, 255, 0.66)):** Main translucent panels over the luminous background.
- **Strong Glass Surface (rgba(255, 255, 255, 0.82)):** Tables, detail panels, cards, inputs, and high-density content.
- **Canvas (#EEF3F2):** Default page base behind the blurred light field.
- **Warm Canvas (#F7F1DE):** Subtle warmth for areas around active workflows and forecasts.
- **Automation Yellow (#FFD936):** Primary action and automation highlight. Use sparingly.
- **Signal Orange (#FF7A1A), Green (#22A566), Blue (#2478D4):** Charts, gauges, live/running states, and severity cues.
- **Critical Red (#E23B3B):** Failed jobs, critical severity, delivery failures, and destructive warnings.

Backgrounds may use large, soft, full-surface color fields that blur together. Do not use isolated decorative blobs or orb shapes.

## Typography

Use a modern sans-serif for interface text and a monospace face for operational numbers, IDs, timestamps, and code-related details.

- **Display:** For dashboard page titles only. Keep compact and avoid oversized hero treatment.
- **Headline:** For section headings in the shell and primary screen regions.
- **Title:** For cards, panels, table groups, and detail headings.
- **Body:** For normal dashboard copy, descriptions, and incident summaries.
- **Body Small:** For metadata, timestamps, helper text, and secondary table details.
- **Data:** For metrics such as incident counts, latency, confidence, token usage, and status totals.
- **Label:** For compact pills, table headers, form labels, and chart legends.

Letter spacing stays at `0`. Do not use viewport-scaled typography. Fit text through layout constraints, wrapping, or truncation rules rather than fluid font scaling.

## Layout

Use a desktop-first operations shell with persistent navigation and a dense content area. The default structure is:

- a fixed-width left rail or compact top rail for primary sections;
- a status strip for backend reachability, runtime mode, queue mode, agent runtime, and delivery modes;
- a main content grid with stable cards, tables, and detail panels;
- right-side or lower detail regions for selected incident context when useful.

Spacing follows a compact 4px-based scale. Use `24px` page gutters, `16px` panel padding, and `44px` table rows as defaults. Prefer stable grid tracks and predictable widths for controls, status pills, counters, and table columns so changing data does not shift the layout.

The interface should reveal operational context immediately. Setup readiness, detection controls, queued jobs, and incident state should be visible without marketing copy or explanatory feature text.

## Elevation & Depth

Depth is created through glass layering, blur, thin borders, and subtle shadows. Main panels should use translucent backgrounds with `backdrop-filter: blur(...)` where supported and a high-opacity fallback where not supported.

Use shadows sparingly:

- ambient panel shadow for the main shell;
- shallow card shadow for data cards that sit above the shell;
- no heavy drop shadows on tables, forms, or small controls.

Charts and gauges can use vivid color, but content surfaces must remain readable. Every frosted panel needs enough opacity and contrast for table text, timestamps, and links.

## Shapes

The shape language is polished but controlled.

- Main glass shell: `12px` radius.
- Repeated cards and table panels: `8px` radius.
- Inputs and compact controls: `6px` to `8px` radius.
- Pills, toggles, and icon buttons: fully rounded where the shape has a known control meaning.

Do not nest cards inside cards. When a section contains repeated items, use one containing panel and individual rows or cards inside it only when each item needs independent scanning.

## Components

- **Application Shell:** Frosted, bounded, desktop dashboard frame over a soft luminous background. It owns navigation, global status, and page content.
- **Navigation:** Compact icon-first controls with text labels where needed. Active state should use a white/glass chip and a small color accent, not a large saturated block.
- **Status Strip:** Shows runtime profile, backend reachability, queue mode, agent runtime, storage mode, Slack mode, and ticket mode. Use pills with clear color accents.
- **Data Cards:** Compact metric blocks with a small label, large data value, delta/status indicator, and miniature trend or sparkline when relevant.
- **Tables:** Dense, quiet, and sortable-looking even before sorting is implemented. Use subtle row dividers, clear status pills, and right-aligned operational numbers.
- **Incident Detail Panels:** Prioritize summary, suspected root cause, evidence, recommended actions, and delivery links. Use sectional dividers instead of nested cards.
- **Buttons:** Primary action uses Automation Yellow. Secondary actions use glass surfaces. Destructive or retry-failure actions use Critical Red only when the action is dangerous or failure-related.
- **Forms:** Compact, labeled fields with inline validation. Keep credential-related UI status-only in Phase 8 unless backend APIs explicitly support safe credential submission.
- **Charts and Gauges:** Use small, readable operational visuals. Gauges are appropriate for compliance/readiness/confidence. Sparklines and segmented bars are appropriate for incidents, jobs, delivery, and severity distribution.
- **Links:** External Slack and ticket links should be visibly actionable, with an icon when available.

## Do's and Don'ts

- Do ground every new UI screen in this design file before adding styles.
- Do keep the dashboard operational on first load; avoid landing-page composition.
- Do use frosted panels, high-opacity content surfaces, and vivid but restrained status color.
- Do reserve Automation Yellow for the primary action or most important automation state on a screen.
- Do make queued, running, completed, failed, and missing-worker states visually distinct.
- Do keep tables, filters, and detail panels dense enough for desktop operations work.
- Do maintain WCAG AA contrast for text over glass surfaces.
- Don't expose raw secrets, tokens, local filesystem paths, or backend `.env` values in the UI.
- Don't use decorative orbs, bokeh blobs, generic gradient hero art, or purely atmospheric imagery.
- Don't make the product feel like a marketing page.
- Don't use a single-hue palette; combine cool glass, warm automation yellow, and clear status colors.
- Don't nest UI cards inside other UI cards.
- Don't let labels, buttons, pills, or table content resize the layout unpredictably.
