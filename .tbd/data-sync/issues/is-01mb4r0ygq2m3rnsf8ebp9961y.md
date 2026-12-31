---
type: is
id: is-01mb4r0ygq2m3rnsf8ebp9961y
title: "PR #1342 A5, C4: Fix structured/index.js mount lifecycle, listener cleanup, promise retry, and navigation sync"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
created_at: 2026-12-31T00:29:30.006Z
updated_at: 2026-12-31T00:29:31.455Z
started_at: 2026-12-31T00:29:31.453Z
---
Review A (A5 High) and Review C (C4 Medium). structured/index.js:224-335: reset table=null on load rejection, prevent DOM clobbering on async mount, return handle synchronously without awaiting initialReady, listen to metabrowser:navigation-fragment + popstate and clean both up, guard stale active.resume(), resetReader() when leaving ?table=, preserve parsedTreeCache and T2 warmup.
