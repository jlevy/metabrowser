---
type: is
id: is-01mamgmg2b74ss1cew2fjgq86g
title: Add compact (16px) and standard (18px ref/tag, 20px badge, 24px pill) tiers and shared badge/tag primitives
kind: task
status: open
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
labels: []
dependencies:
  - type: blocks
    target: is-01mamgmgpveqsssz82hk66bccn
  - type: blocks
    target: is-01mamgmh8w1ckqh11w40hw93jw
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
created_at: 2026-12-24T17:12:31.050Z
updated_at: 2026-12-24T18:13:30.129Z
---

## Notes

Top-level branch chooser in the Files tab nav bar (.source-ref-selector, src/metabrowser/static/source-ref-selector.js) must render the current/main branch as a standard (18px, non-compact) .git-ref chip in all current-branch modes (working tree and mirror/pinned).
