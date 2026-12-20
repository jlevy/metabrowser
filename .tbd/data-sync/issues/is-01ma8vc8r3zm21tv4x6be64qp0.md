---
type: is
id: is-01ma8vc8r3zm21tv4x6be64qp0
title: "Review A A2 (pull request #1134): Quantize now_s consistently for ETag/body parity and skip memoizing transient churn failures"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:22.563Z
updated_at: 2026-12-20T04:46:56.929Z
started_at: 2026-12-20T04:36:45.919Z
closed_at: 2026-12-20T04:46:56.929Z
close_reason: "Fixed in 86bb5e488: quantized omitted now_s to 60s minute boundary for relative windows before get_pulse so ETag and body match, and skipped keep_answer on transient churn failures (too_costly/git_failed); verified by test_relative_window_quantizes_now_for_etag_and_skips_memoizing_transient_churn_failures."
resolution: null
duplicate_of: null
---
High. src/metabrowser/git/routes.py:368-388, 409-416. Unquantized now_s mismatches minute clock_key; transient churn failures pinned in GIT_ANSWERS. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
