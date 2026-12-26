---
type: is
id: is-01masgc3zs0w4wgf3s0r7g3ssh
title: Fix vertical spacing stretch on short PR and Issue pages (.content-body CSS Grid align-content)
kind: bug
status: closed
priority: 1
version: 5
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01masgcch59jx1yat2kwd755zr
  - type: blocks
    target: is-01masgctjzjqmw4sbt1dhncmb5
parent_id: is-01masgbp4yf2j68jz5h70k307q
hold: null
hold_until: null
review: null
created_at: 2026-12-26T15:44:08.696Z
updated_at: 2026-12-26T18:31:45.487Z
started_at: 2026-12-26T16:21:50.612Z
closed_at: 2026-12-26T18:31:45.487Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Root cause: .preview-pane is flex-column and .content-body sets flex: 1, stretching .github-pull to full viewport height. At >= 68rem, .github-pull:has(> .github-rail-slot:not([hidden])) switches to display: grid without align-content: start, causing CSS Grid to stretch implicit auto rows (header, tabs, stickySlot, body) evenly across the viewport height on short PRs and creating huge gaps above and below the tab bar. Fix: enforce content-independent vertical packing (align-content: start; keep header/tabs outside the two-column body/rail grid), audit every display: grid inside .content-body across all plugins, document the invariant in docs/design-system.md, and add both a static CSS gate and a tall-viewport (1440x1200) Chrome invariance test comparing short vs. long PR/Issue vertical gaps.
