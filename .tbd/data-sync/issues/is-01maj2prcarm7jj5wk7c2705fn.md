---
type: is
id: is-01maj2prcarm7jj5wk7c2705fn
title: Fix ambiguous 7-char short SHA collision in devtools/suite_report.py and tests/test_suite_report.py
kind: bug
status: closed
priority: 2
version: 3
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-23T18:30:36.168Z
updated_at: 2026-12-23T21:11:44.772Z
started_at: 2026-12-23T18:50:27.145Z
closed_at: 2026-12-23T21:11:44.772Z
close_reason: "Merged PR #1156"
resolution: null
duplicate_of: null
---
Observed on PR #1145 CI run 51404883670 (unit 3.13 shard 3/4): GitHub's synthetic merge commit started with c3a93c8, colliding with existing blob c3a93c808e1ebe7c201e64a4baf519917485fcd9. tests/test_suite_report.py:261 called suite_report.describe(short_commit(HEAD)) which invokes git rev-parse c3a93c8 without ^{commit} and exited 128 on ambiguity. Disambiguate commit refs with ^{commit} in devtools/suite_report.py and pass full or git-disambiguated short SHA in tests/test_suite_report.py.
