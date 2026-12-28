---
type: is
id: is-01maww1zzy6dfg789m7gqz9hdf
title: CLI-first user-facing event log rows with full untruncated git/gh arguments
kind: feature
status: in_progress
priority: 2
version: 8
delegate: antigravity-832dc705@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-27T23:06:03.133Z
updated_at: 2026-12-28T03:48:22.494Z
started_at: 2026-12-27T23:15:30.588Z
---
Promote real user-facing gh and git CLI invocations (with clear semantics and full untruncated parameters/details) instead of opaque internal Python job names like pull_cores._prepare at the top level of Cloud Status / Event Log rows; reveal internal job/function context cleanly at a deeper level; eliminate silent ellipsis (...) hiding long argument values while preserving secret redaction.

## Notes

PR #1269 (https://github.com/jlevy/metabrowser/pull/1269), branch feat/cli-first-event-log-rows, formal Stack #1270 on Layer 1 PR #1267 (d3f02f633). Head: 58cd2d5eba461535ea616e60db495e1f330aff8c. Cleanup pass removed superfluous live-view ETag/304/_TABLES_LOCK layer (event_log_route.py restored to d3f02f633), fixed Review C (C1-C3), simplified event_log_semantics.py and buildParamsList, refreshed guided-review (7/7 ready) + stack-review (10/10 ready), and posted Review C dispositions.
