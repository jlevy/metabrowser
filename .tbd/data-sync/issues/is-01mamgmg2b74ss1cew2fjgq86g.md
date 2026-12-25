---
type: is
id: is-01mamgmg2b74ss1cew2fjgq86g
title: Add compact (16px) and standard (18px ref/tag, 20px badge, 24px pill) tiers and shared badge/tag primitives
kind: task
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mamgmgpveqsssz82hk66bccn
  - type: blocks
    target: is-01mamgmh8w1ckqh11w40hw93jw
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
hold: null
hold_until: null
review: null
created_at: 2026-12-24T17:12:31.050Z
updated_at: 2026-12-25T12:47:18.361Z
started_at: 2026-12-24T18:26:33.468Z
closed_at: 2026-12-25T12:47:18.361Z
close_reason: "Landed on main in formal Stack #1197 (#1195, #1196, #1198, #1199, #1206, #1207, #1208, #1210, #1211, #1224)"
resolution: null
duplicate_of: null
---

## Notes

Top-level branch chooser in the Files tab nav bar (.source-ref-selector, src/metabrowser/static/source-ref-selector.js) must render the current/main branch as a standard (18px, non-compact) .git-ref chip in all current-branch modes (working tree and mirror/pinned).
