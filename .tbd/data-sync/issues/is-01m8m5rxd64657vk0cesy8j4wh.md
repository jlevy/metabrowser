---
type: is
id: is-01m8m5rxd64657vk0cesy8j4wh
title: Validate uniform layouts in guided pull request and stack reviews
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-24-guided-review-groups.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1027
    at: 2026-12-02T23:56:44.363Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8806zrnxn9jwj89hffd2yv7
hold: null
hold_until: null
created_at: 2026-11-29T17:31:17.794Z
updated_at: 2026-12-02T23:56:44.364Z
started_at: 2026-11-29T17:31:19.094Z
---
Keep published unmarked flat and mixed guides readable. Let authors opt in to a flat or fully grouped layout using collection schema validation in both fences. Align the format and skill examples, test both layouts and legacy compatibility, and demonstrate the layout on the existing Trade Runner review.

## Notes

2026-11-29: Independent review cleared 848bfab92355d4498a7571a0e5a0fbdf56beded0 on codex/guided-review-uniform-layouts. Parser, route, Chrome, skill, schema and type checks passed, plus dependency audits and wheel checks. Application polling mode fixed the external-volume watcher probe. The local pre-push retry lost /Volumes/spud-ext2 before publishing. macOS no longer lists the physical disk. Both Trading PR guides and stack #1317 were verified with the exact candidate. Resume when the scratch volume is writable, run the standard pre-push gate, open one PR against main, post the exact-head review, then merge only after GitHub and main CI gates pass.

2026-11-29 update: The external volume is back. The first completed hook passed lint and all pytest tiers. Two golden files differed only because native watcher expectations were run with WATCHFILES_FORCE_POLLING. Both passed unchanged with native watching (31 commands). The full pre-push retry uses polling for pytest and unsets it for the goldens without changing the tree or skipping any tests. After it publishes, record the review and verify the PR and main CI gates before merging. The replacement standalone Trading guide has five ready steps under both released and candidate readers. The candidate also parses the same guide with an explicit flat layout.
