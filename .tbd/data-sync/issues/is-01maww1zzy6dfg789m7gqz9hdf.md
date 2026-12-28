---
type: is
id: is-01maww1zzy6dfg789m7gqz9hdf
title: CLI-first user-facing event log rows with full untruncated git/gh arguments
kind: feature
status: in_progress
priority: 2
version: 3
delegate: antigravity-832dc705@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-27T23:06:03.133Z
updated_at: 2026-12-28T00:43:02.929Z
started_at: 2026-12-27T23:15:30.588Z
---
Promote real user-facing gh and git CLI invocations (with clear semantics and full untruncated parameters/details) instead of opaque internal Python job names like pull_cores._prepare at the top level of Cloud Status / Event Log rows; reveal internal job/function context cleanly at a deeper level; eliminate silent ellipsis (...) hiding long argument values while preserving secret redaction.

## Notes

PR: https://github.com/jlevy/metabrowser/pull/1269 (branch feat/cli-first-event-log-rows, head f141a7ca754f1f6b1e7d5d57c38273222ca2b620, formally stacked on #1267 in GitHub stack #1270). Guided review verified (7/7 steps, 27/27 refs ready, 0 warnings).
