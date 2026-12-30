---
type: is
id: is-01mb1rb7s7t0ma4w5demfj0gd5
title: "Phase 1-1: Canonical Events verb table, extended models, and zero-cost GitHub signal enrichment"
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1rb8d9s0zdwj42vx2e2hr5
parent_id: is-01mb1n7k8yt2038tye9jscvydz
hold: null
hold_until: null
review: null
created_at: 2026-12-29T20:37:23.878Z
updated_at: 2026-12-30T01:38:29.746Z
started_at: 2026-12-29T20:39:13.924Z
closed_at: 2026-12-30T01:38:29.746Z
close_reason: "Merged in formal Stack #1307 (PRs #1304, #1305, #1306 -> b9be9fe)"
resolution: null
duplicate_of: null
---
Create src/metabrowser/updates/verbs.py, extend models.py and registry.py (stack-merged, stack-opened, ready-for-review, tier, verb, associated/associated_count/associated_truncated, anchored_now, raw_counts_by_kind); enrich github/activity.py (PullRequestReviewCommentEvent, ready_for_review, IssuesEvent closer actor, include_stacks=True, verb-free subject titles).
