---
type: is
id: is-01mamffcfs79fhert4z79ffg5x
title: Integrate repeatable Pulse, Activity, and Contributors visual/frontend/backend benchmark into explorations/performance-loop
kind: feature
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1191
    at: 2026-12-24T18:02:34.560Z
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01m9twcn4jcva1ffc97arqxgw6
hold: null
hold_until: null
review: null
created_at: 2026-12-24T16:52:14.968Z
updated_at: 2026-12-24T21:53:09.160Z
started_at: 2026-12-24T16:52:16.344Z
closed_at: 2026-12-24T21:53:09.160Z
close_reason: "Merged to main via Formal Stack #1147 PR #1191 (8d0996571)"
resolution: null
duplicate_of: null
---
Promote the Pulse, Activity, Contributors, and Overview backend caching/serving, frontend navigation, and visual-flicker (RECREATED_LOADING, CLS, breathing-box span, gh-requests) profiling harness from session scratch into explorations/performance-loop/ as a repeatable CLI-runnable benchmark suite, register hypotheses in plan-2026-08-21-load-time-performance.md, record schema-valid diagnostic and paired experiment entries (passing tests/test_experiment_storage.py and run.py report), and document how to rerun on any baseline vs candidate build.

## Notes

Added user requirement: include a transparent, versioned multi-component weighted composite performance score (0-100) across visual_stability (25%), overview_landing (20%), tab_responsiveness (25%), backend_serving (20%), and provider_refresh (10%, re-normalized offline) with anti-tradeoff per-component regression guards so autonomous performance research loops improve the whole UI holistically without neglecting any element.
