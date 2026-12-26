---
type: is
id: is-01masgckfmf6a6ckeb8e1sxgqp
title: Fix narrow-pane (< 70rem) GitHub metadata rail placement, borderless disclosure styling, and compact wrapping layout
kind: task
status: in_progress
priority: 1
version: 3
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01masgctjzjqmw4sbt1dhncmb5
parent_id: is-01masgbp4yf2j68jz5h70k307q
hold: null
hold_until: null
created_at: 2026-12-26T15:44:24.563Z
updated_at: 2026-12-26T16:21:50.674Z
started_at: 2026-12-26T16:21:50.674Z
---
Fix narrow-pane (< 70rem) regressions in src/metabrowser/builtin_plugins/github/metadata-rail.js, styles.css, pull-page.js, and issue-page.js: place the narrow metadata rail above the conversation body (immediately under header/tabs, not buried at the bottom below all comments); align its horizontal bounds to --content-padding-x; replace the shaded rounded .github-rail-narrow-disclosure card box with a flat borderless --bg disclosure matching Document FRONTMATTER/DIAGNOSTICS and Overview's narrow .repo-pulse-rail; strip the duplicate native <summary> ::-webkit-details-marker beside .section-disclosure-trigger's trailing chevron; and render expanded narrow rail sections in a compact wrapping flow/grid rather than a tall single-column stack.
