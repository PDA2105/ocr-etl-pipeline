---
name: ui-enterprise-saas
description: >-
  Design and build clean, minimal enterprise SaaS interfaces with light slate
  surfaces, clear data hierarchy, status badges, and split-view review layouts.
  Use when creating or restyling web UI screens, dashboards, data tables, forms,
  or Streamlit/React/Tailwind pages for business tools, analytics, or
  human-in-the-loop review workflows.
---

# ui-enterprise-saas

Create consistent, readable enterprise SaaS interfaces built around light neutral surfaces, structured layouts, and explicit status feedback so users can scan data and act quickly.

## When to Use

- Building new dashboards, admin panels, or data-review pages in React, Tailwind CSS, or Streamlit.
- Restyling an existing interface to look clean, minimal, and production-ready for business users.
- Designing human-in-the-loop workflows such as document verification, record approval, or error quarantine review.

## Visual System

Apply one cohesive palette across every screen:

- **Backgrounds and surfaces:** Use pure white (`#FFFFFF`) for primary cards and panels, and soft slate (`#F8FAFC` or `#F5F6F8`) for page backgrounds and subtle section containers. Keep borders thin and cool-toned (`#E2E8F0`).
- **Typography:** Pair dark slate primary text (`#0F172A`) with muted slate labels and helper text (`#475569` or `#64748B`). Right-align numeric columns and use tabular numbers (`font-variant-numeric: tabular-nums`) so totals and currencies line up cleanly.
- **Accents and status colors:** Reserve strong color strictly for actions and states:
  - **Primary action / active nav:** blue (`#2563EB`) or indigo (`#4F46E5`).
  - **Valid / approved / completed:** emerald (`#059669` text on `#ECFDF5` badge).
  - **Warning / needs review / pending:** orange or amber (`#D97706` text on `#FFFBEB` badge).
  - **Error / rejected / invalid:** red (`#DC2626` text on `#FEF2F2` badge).

**Why:** Limiting bright hues to status badges and primary buttons prevents visual fatigue and makes anomalies stand out immediately during long review sessions.

## Layout Patterns

Choose the layout that matches the user's primary task:

### Dashboard and Analytics Pages

- **Top row:** concise KPI cards (label, main value, short delta or status note).
- **Main body:** balanced chart or summary section followed by a searchable, filterable data table.
- Keep filters grouped in a single horizontal bar above the content rather than scattering them across cards.

### Split-View Review Pages (Human-in-the-Loop)

- **Left column:** source artifact (document preview, image viewer, or raw payload).
- **Right column:** structured form showing extracted or editable fields, inline validation messages, and a clear status badge per field.
- **Action bar:** disable final export or approve buttons until every required field passes validation. Record before/after values when users override a field.

### Tables and Error Queues

- Show concise column headers, row status badges, and explicit reason codes for quarantined or failed records.
- Provide empty states (clear message when no records match filters) and loading/error states instead of blank screens.

## Implementation Steps

1. **Check the stack first:** Match existing project tooling (Streamlit components/CSS, or React + Tailwind CSS) without introducing unnecessary UI libraries.
2. **Define shared tokens:** Put colors, spacing, and badge mappings in one config or CSS module so every page stays consistent.
3. **Keep UI thin:** Do not embed business validation rules, regex parsers, or raw database queries inside UI components. Call application-layer functions and render their structured results.
4. **Verify states:** Test populated, empty, warning, and error states on a typical laptop viewport (`1366x768` or `1920x1080`) and confirm controls never overlap or clip text.

## Gotchas

- Avoid dark-heavy themes or saturated neon gradients for data-entry and reporting tools unless explicitly requested.
- Avoid putting raw JSON blobs directly in primary table cells; summarize with a short reason code and place full raw details in an expandable drawer or modal.
- Avoid mixing multiple accent colors on the same action group; keep one obvious primary button per view.
