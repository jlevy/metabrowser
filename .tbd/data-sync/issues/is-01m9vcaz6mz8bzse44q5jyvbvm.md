---
type: is
id: is-01m9vcaz6mz8bzse44q5jyvbvm
title: "PR #1117 A2: PR files tree scroll anchoring bypassed on 0->N, chrome height, and >40-row inserts"
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-94af4ce1@macbookpro
labels: []
dependencies: []
parent_id: is-01m9vcajzhn2dkt60ztm5efkc0
hold: null
hold_until: null
review: null
created_at: 2026-12-14T22:56:23.762Z
updated_at: 2026-12-15T00:23:18.361Z
started_at: 2026-12-14T22:56:29.587Z
closed_at: 2026-12-15T00:23:18.361Z
close_reason: "Fixed A2 in 5667690: wrapped all paint height mutations in preserveScrollAnchor including 0->N and >FILE_ROWS_OVERSCAN inserts; verified in github-pull-files-focus-behavior.js"
resolution: null
duplicate_of: null
---
PR #1117 finding A2 (High)
Locations: src/metabrowser/builtin_plugins/github/pull-files-view.js:336-367, 417-509
Review: https://github.com/jlevy/metabrowser/pull/1117#pullrequestreview-6340871141
Summary: PR files tree scroll anchoring bypassed on 0->N, chrome height, and >40-row inserts
