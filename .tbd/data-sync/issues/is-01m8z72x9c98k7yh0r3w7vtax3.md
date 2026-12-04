---
type: is
id: is-01m8z72x9c98k7yh0r3w7vtax3
title: "PR #1066 B2: promote quiet origin work on chooser entry"
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z718917xseqhk72184g3n8
hold: null
hold_until: null
review: null
created_at: 2026-12-04T00:25:52.683Z
updated_at: 2026-12-04T00:58:14.031Z
started_at: 2026-12-04T00:26:28.424Z
closed_at: 2026-12-04T00:58:14.030Z
close_reason: "Fixed in 51229f01 and retained at final head 234a2eeb: production controller and actual refs-route test confirm explicit joins promote quiet work with one fetch; old JavaScript replay fails. Independent follow-up confirms. Disposition https://github.com/jlevy/metabrowser/pull/1066#issuecomment-7397296112 . Parent remains open for CI."
resolution: null
duplicate_of: null
---
Review B2 (Medium), src/metabrowser/static/source-ref-selector.js:1071, https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181084274. Skipping the explicit refs POST when a GET sees refreshing can leave quiet preemptible work unpromoted. Each eligible visit must send or share its explicit refs ask, while later filters and polls remain read-only.
