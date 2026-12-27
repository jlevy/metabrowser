---
type: is
id: is-01m8n7bbhcfw3a11r15wv5q2ay
title: "Bound provider recovery: a reopen budget across recoveries, a visible failed state, bounded reopens, and panic recovery on reads"
kind: bug
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/975
    at: 2026-11-30T06:54:15.299Z
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m7p4c19n2bybj7mna4qgwean
hold: null
hold_until: null
review: null
created_at: 2026-11-30T03:18:05.100Z
updated_at: 2026-12-27T15:40:37.403Z
started_at: 2026-11-30T04:44:30.178Z
closed_at: 2026-12-27T15:40:37.403Z
close_reason: "Superseded with closed parent epic mb-r75q (#498-#520 / stack #682 closed unmerged in favor of #1003 and plan-2026-12-01-swappable-inventory-backend-on-fdu.md)."
resolution: null
duplicate_of: null
---
Fdu swap stack 4a, on top of #520. Fixes from the 2026-11-30 swap-safety review (items 1,2,3,5,8,9): _request_recovery restarts a supervisor after every successful reopen so RECOVERY_ATTEMPT_DELAYS_S never trips (170 reopens in 5 s); a failed root stays 503 'retry in 1 s' forever and no route reports provider_failure; a hanging reopen holds the coordinator lock and blocks close; a BaseException from a provider read starts no recovery; abandoned closes are never joined; coordinator.py:1013 comment is wrong. Also review A1/A8 on #519/#520 and mb-6o0l.
