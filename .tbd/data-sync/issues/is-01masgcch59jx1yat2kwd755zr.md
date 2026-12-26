---
type: is
id: is-01masgcch59jx1yat2kwd755zr
title: Harmonize GitHub PR and Issue metadata rail typography, dividers, empty-field handling, and shared wide-pane layout
kind: task
status: closed
priority: 1
version: 6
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
review: null
created_at: 2026-12-26T15:44:17.444Z
updated_at: 2026-12-26T18:31:45.519Z
started_at: 2026-12-26T16:21:50.660Z
closed_at: 2026-12-26T18:31:45.519Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Align src/metabrowser/builtin_plugins/github/metadata-rail.js, styles.css, pull-page.js, and issue-page.js with the unified Companion Rail contract: replace bespoke sentence-case .github-rail-heading and .github-rail-sublabel with the design system's uppercase bold tracked heading grammar (matching TOC/Overview rails and .heading-tally); remove per-section border-bottom dividers (honoring Section-level dividers); unify PR and Issue onto ONE shared body+rail layout container querying @container kpress-doc (width >= 70rem) instead of two divergent 68rem local containers; anchor the 15rem rail 3rem right of the reading column (never stranded at the far-right viewport edge with zero right gutter or misaligned top padding); declare --reading-unit on .preview-pane > * so PRs and Issues center when nav is collapsed; and resolve empty-field clutter and Labels duplication with the page header.

## Notes

Keep PR/Issue's richer internal metadata structure and weight hierarchy, drawn strictly from shared design-system visual vocabularies (tokens, uppercase tracked heading grammar, shared badges/chips/actors, no inter-item dividers, unified 70rem kpress-doc geometry).
