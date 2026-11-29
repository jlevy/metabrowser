---
type: is
id: is-01m8mry28843vdnq2qdb82dv3k
title: Place Markdown link identity icons before their labels
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/970
    at: 2026-11-29T23:21:45.068Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
parent_id: is-01m7wys8y3epj61gncgjakhsd0
hold: null
hold_until: null
created_at: 2026-11-29T23:06:09.540Z
updated_at: 2026-11-29T23:21:45.071Z
started_at: 2026-11-29T23:14:10.382Z
---
Make the shared external link decorator put GitHub and other supplied destination identity marks before the text in rendered Markdown and its callers. Preserve link text, wrapping, image-only behavior, navigation, focus and accessibility. Verify real Markdown, link variants and updated live behavior, document the leading identity-icon convention, and land a separate reviewed PR.
