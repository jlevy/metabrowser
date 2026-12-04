---
type: is
id: is-01m8z21dggyxv1pfh3x1n1vwr2
title: Refresh origin-backed revision lists when opened and show shared operation state
kind: bug
status: in_progress
priority: 2
version: 4
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T00:17:19.289Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01m8z718917xseqhk72184g3n8
hold: null
hold_until: null
created_at: 2026-12-03T22:57:40.879Z
updated_at: 2026-12-04T00:24:58.400Z
started_at: 2026-12-03T22:58:01.623Z
---
Entering the Files chooser's origin-backed Tags or Remotes list must request real asynchronous fresh origin data, deduplicate in-flight work, preserve cached rows and polling bounds, and use shared progress/failure UI with compact timestamp freshness instead of the normal ready-state explanatory paragraph. Preserve local/mirror ref/filter and typed failure/cancellation behavior; cover the exact production controller with focused browserless sessions and goldens. Separate from CLI 0.17.0 release verification.
