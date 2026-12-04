---
type: is
id: is-01m8z72wtvyzaxyzrjhqjjq8km
title: "PR #1066 B1: keep refs and origin success state consistent"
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
created_at: 2026-12-04T00:25:52.218Z
updated_at: 2026-12-04T00:58:13.693Z
started_at: 2026-12-04T00:26:28.417Z
closed_at: 2026-12-04T00:58:13.691Z
close_reason: "Fixed in 51229f01 and retained at final head 234a2eeb: four read-boundary cases pass and fail against the exact old route; independent Astra follow-up confirms the bounded reread. Disposition https://github.com/jlevy/metabrowser/pull/1066#issuecomment-7397296112 . Parent remains open for CI."
resolution: null
duplicate_of: null
---
Review B1 (Medium), src/metabrowser/source_routes.py:801 and :827, https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181084274. A fetch completing after Git refs are read can attach its new successful age to stale rows and stop polling. Bracket fetch-sensitive reads, reread once on crossing, and keep a conservative polling state without memoization on a second crossing.
