---
type: is
id: is-01maq0tqhb983w5axv8b3p7y71
title: Check whether /pulls repeats pulls-refresh every 10 s on a mirror
kind: task
status: closed
priority: 3
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
created_at: 2026-12-25T16:34:01.387Z
updated_at: 2026-12-27T15:41:44.352Z
started_at: 2026-12-26T01:07:51.529Z
closed_at: 2026-12-26T05:18:54.527Z
close_reason: "Not a bug, checked 2026-12-26 in a real browser: an untouched mirror and an untouched checkout both send pulls-refresh every 10 s, each answered not_due, with or without a reset. It is the usual cadence."
resolution: null
duplicate_of: null
---
Observed in review of Stack 1230, not baselined: on the mirror stand-in, pulls-refresh repeated every 10 s after a reset, while the checkout stand-in sent one. Establish whether an untouched mirror page does the same (then it is the usual cadence) or whether the reset leaves it polling.
