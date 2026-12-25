---
type: is
id: is-01maq0tqhb983w5axv8b3p7y71
title: Check whether /pulls repeats pulls-refresh every 10 s on a mirror
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
created_at: 2026-12-25T16:34:01.387Z
updated_at: 2026-12-25T16:34:01.387Z
---
Observed in review of Stack 1230, not baselined: on the mirror stand-in, pulls-refresh repeated every 10 s after a reset, while the checkout stand-in sent one. Establish whether an untouched mirror page does the same (then it is the usual cadence) or whether the reset leaves it polling.
