---
type: is
id: is-01maw1ja3jvgrx8pge5f5z3kft
title: PR readiness reports 'Checks failing' when superseded cancelled workflow runs sit beside a passing CI run on the same commit
kind: bug
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-26-pull-request-merge-readiness.md
labels: []
dependencies: []
parent_id: is-01m8be438xa5kc27fpbd5rkbcy
child_order_hints:
  - is-01maw4y6qbgpz5m1jan2x0kvq0
  - is-01maw4y7ty0byezryt9htvr707
  - is-01maw4y8taqmz9zm5gb0pqsg4d
review: null
created_at: 2026-12-27T15:23:06.224Z
updated_at: 2026-12-27T23:32:47.591Z
closed_at: 2026-12-27T18:02:14.555Z
close_reason: "Fixed, reviewed, verified, and merged into main via PR #1259 (7958225e8)"
resolution: null
duplicate_of: null
---
Observed live on PRs #1254, #1255, and #1257 after pushing a stack: GitHub Actions ran two concurrent CI runs on the same commit SHA and cancelled the older one mid-plan (leaving 10 CANCELLED check-runs, including 5 unexpanded matrix jobs like 'unit (${{ matrix.python-version }}, ${{ matrix.shard }})'), while the newer run passed 24/24 including ci-ok. GitHub GraphQL statusCheckRollup.state is SUCCESS and mergeStateStatus is CLEAN (fail=0, required_failing=0), yet GET /api/plugin/github/pull-statuses counts all 10 cancelled check-runs from the superseded run and reports checks.state='failure' and readiness.verdict='checks_failing' ('Some checks were cancelled: 10 cancelled, and 24 successful.'). Fix: deduplicate/ignore check-runs belonging to superseded cancelled workflow runs or align checks.state with GitHub's latest workflow run / statusCheckRollup semantics.
