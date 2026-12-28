---
type: is
id: is-01maww1zzy6dfg789m7gqz9hdf
title: CLI-first user-facing event log rows with full untruncated git/gh arguments
kind: feature
status: in_progress
priority: 2
version: 5
delegate: antigravity-832dc705@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-27T23:06:03.133Z
updated_at: 2026-12-28T01:44:22.910Z
started_at: 2026-12-27T23:15:30.588Z
---
Promote real user-facing gh and git CLI invocations (with clear semantics and full untruncated parameters/details) instead of opaque internal Python job names like pull_cores._prepare at the top level of Cloud Status / Event Log rows; reveal internal job/function context cleanly at a deeper level; eliminate silent ellipsis (...) hiding long argument values while preserving secret redaction.

## Notes

PR: https://github.com/jlevy/metabrowser/pull/1269 (branch feat/cli-first-event-log-rows, head b9d0889b6bd95faafca5e413e5eb1d71ac64e9e2, stacked on #1267 head d3f02f633 in formal Stack #1270). Addressed all Review A findings A1-A11 in b9d0889b6 and posted formal dispositions; both guided-review (7/7) and stack-review (10/10) verified ready with 0 warnings.
