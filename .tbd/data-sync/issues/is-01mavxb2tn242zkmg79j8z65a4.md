---
type: is
id: is-01mavxb2tn242zkmg79j8z65a4
title: "PR #1254 C1: avoid duplicate GET when a second projection surface mounts during recoverInitialRead"
kind: bug
status: open
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-27T14:09:15.092Z
updated_at: 2026-12-27T15:41:44.352Z
---
Deferred from PR #1254 Review C (C1, Low) at 0db11b52c. Because controls.track resets raw owner.freshness from 'error' to 'absent' when owner.value === undefined, acquiring a second surface (store.projection(ref)) while recoverInitialRead is in flight hits 'if (retained.freshness === "absent")' in plugin-sdk-views.js:6147, aborting the first GET and issuing a duplicate GET (converges cleanly to 'current'). Fix: check reportedFreshness(retained) === 'absent' at :6147 and bump retained.epoch when trackedWork(retained) > 0 in release() at :6222.
