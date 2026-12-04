---
type: is
id: is-01m8z72x9c98k7yh0r3w7vtax3
title: "PR #1066 B2: promote quiet origin work on chooser entry"
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z718917xseqhk72184g3n8
hold: null
hold_until: null
created_at: 2026-12-04T00:25:52.683Z
updated_at: 2026-12-04T00:26:28.424Z
started_at: 2026-12-04T00:26:28.424Z
---
Review B2 (Medium), src/metabrowser/static/source-ref-selector.js:1071, https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181084274. Skipping the explicit refs POST when a GET sees refreshing can leave quiet preemptible work unpromoted. Each eligible visit must send or share its explicit refs ask, while later filters and polls remain read-only.
