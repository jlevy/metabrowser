---
type: is
id: is-01masgcch59jx1yat2kwd755zr
title: Harmonize GitHub PR and Issue metadata rail typography, dividers, empty-field handling, and shared wide-pane layout
kind: task
status: in_progress
priority: 1
version: 5
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01masgckfmf6a6ckeb8e1sxgqp
  - type: blocks
    target: is-01masgctjzjqmw4sbt1dhncmb5
parent_id: is-01masgbp4yf2j68jz5h70k307q
hold: null
hold_until: null
created_at: 2026-12-26T15:44:17.444Z
updated_at: 2026-12-26T16:21:50.660Z
started_at: 2026-12-26T16:21:50.660Z
---
Align src/metabrowser/builtin_plugins/github/metadata-rail.js, styles.css, pull-page.js, and issue-page.js with the unified Companion Rail contract: replace bespoke sentence-case .github-rail-heading and .github-rail-sublabel with the design system's uppercase bold tracked heading grammar (matching TOC/Overview rails and .heading-tally); remove per-section border-bottom dividers (honoring Section-level dividers); unify PR and Issue onto ONE shared body+rail layout container querying @container kpress-doc (width >= 70rem) instead of two divergent 68rem local containers; anchor the 15rem rail 3rem right of the reading column (never stranded at the far-right viewport edge with zero right gutter or misaligned top padding); declare --reading-unit on .preview-pane > * so PRs and Issues center when nav is collapsed; and resolve empty-field clutter and Labels duplication with the page header.

## Notes

Keep PR/Issue's richer internal metadata structure and weight hierarchy, drawn strictly from shared design-system visual vocabularies (tokens, uppercase tracked heading grammar, shared badges/chips/actors, no inter-item dividers, unified 70rem kpress-doc geometry).
