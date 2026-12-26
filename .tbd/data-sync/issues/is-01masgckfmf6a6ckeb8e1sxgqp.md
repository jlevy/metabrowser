---
type: is
id: is-01masgckfmf6a6ckeb8e1sxgqp
title: Fix narrow-pane (< 70rem) GitHub metadata rail placement, borderless disclosure styling, and compact wrapping layout
kind: task
status: closed
priority: 1
version: 4
delegate: antigravity-99f81b03@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01masgctjzjqmw4sbt1dhncmb5
parent_id: is-01masgbp4yf2j68jz5h70k307q
hold: null
hold_until: null
review: null
created_at: 2026-12-26T15:44:24.563Z
updated_at: 2026-12-26T18:31:45.525Z
started_at: 2026-12-26T16:21:50.674Z
closed_at: 2026-12-26T18:31:45.525Z
close_reason: "Merged in PR #1258 (merge commit 8737b7963, head c3c6e51f3); Round 1 Review A (#pullrequestreview-6516103380), Round 2 Review B (#pullrequestreview-6516226121), Round 3 Review C Approve (#pullrequestreview-6516299634); PR CI 51987649884 and post-merge main CI 51989208345 both passed 100% green."
resolution: null
duplicate_of: null
---
Fix narrow-pane (< 70rem) regressions in src/metabrowser/builtin_plugins/github/metadata-rail.js, styles.css, pull-page.js, and issue-page.js: place the narrow metadata rail above the conversation body (immediately under header/tabs, not buried at the bottom below all comments); align its horizontal bounds to --content-padding-x; replace the shaded rounded .github-rail-narrow-disclosure card box with a flat borderless --bg disclosure matching Document FRONTMATTER/DIAGNOSTICS and Overview's narrow .repo-pulse-rail; strip the duplicate native <summary> ::-webkit-details-marker beside .section-disclosure-trigger's trailing chevron; and render expanded narrow rail sections in a compact wrapping flow/grid rather than a tall single-column stack.
