---
type: is
id: is-01masgc3zs0w4wgf3s0r7g3ssh
title: Fix vertical spacing stretch on short PR and Issue pages (.content-body CSS Grid align-content)
kind: bug
status: open
priority: 1
version: 3
labels: []
dependencies:
  - type: blocks
    target: is-01masgcch59jx1yat2kwd755zr
  - type: blocks
    target: is-01masgctjzjqmw4sbt1dhncmb5
parent_id: is-01masgbp4yf2j68jz5h70k307q
created_at: 2026-12-26T15:44:08.696Z
updated_at: 2026-12-26T15:44:31.838Z
---
Root cause: .preview-pane is flex-column and .content-body sets flex: 1, stretching .github-pull to full viewport height. At >= 68rem, .github-pull:has(> .github-rail-slot:not([hidden])) switches to display: grid without align-content: start, causing CSS Grid to stretch implicit auto rows (header, tabs, stickySlot, body) evenly across the viewport height on short PRs and creating huge gaps above and below the tab bar. Fix: enforce content-independent vertical packing (align-content: start; keep header/tabs outside the two-column body/rail grid), audit every display: grid inside .content-body across all plugins, document the invariant in docs/design-system.md, and add both a static CSS gate and a tall-viewport (1440x1200) Chrome invariance test comparing short vs. long PR/Issue vertical gaps.
