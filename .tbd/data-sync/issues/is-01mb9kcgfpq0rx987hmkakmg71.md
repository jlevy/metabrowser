---
type: is
id: is-01mb9kcgfpq0rx987hmkakmg71
title: Stop double-counting single gh api failures across gh.py, pull_list_probe.py, and served_pull.py
kind: bug
status: closed
priority: 1
version: 2
labels: []
dependencies: []
parent_id: is-01mb9kc18h4y42dmy02w3wzfzr
review: null
created_at: 2027-01-01T21:44:38.132Z
updated_at: 2027-01-02T00:30:00.836Z
closed_at: 2027-01-02T00:30:00.836Z
close_reason: "Merged in PR #1428 (Stack #1434)"
resolution: null
duplicate_of: null
---
gh_api() calls _record_gh_failure() -> coord.record_failure() and then raises; ListProbe._run() (pull_list_probe.py:460) and ServedPull._probe() (served_pull.py:1010) catch the wrapped PullDataError and call coord.record_failure() a second time for the same single request, doubling backoff. Record each failure at most once.
