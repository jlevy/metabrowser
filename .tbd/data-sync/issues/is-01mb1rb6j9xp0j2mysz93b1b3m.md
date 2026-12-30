---
type: is
id: is-01mb1rb6j9xp0j2mysz93b1b3m
title: "Phase 0B-2: Unify Issue and PR nav, overview, and detail header/sticky rendering with parity tests"
kind: feature
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-events-model-and-activity-feed.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1rb90shybcbs8n1ejpqdd5
parent_id: is-01mb1n7k8yt2038tye9jscvydz
hold: null
hold_until: null
review: null
created_at: 2026-12-29T20:37:22.632Z
updated_at: 2026-12-30T00:33:47.228Z
started_at: 2026-12-29T20:39:13.273Z
closed_at: 2026-12-30T00:33:47.228Z
close_reason: "Merged in formal GitHub Stack #1300 (PRs #1296, #1297, #1298, #1299 -> main 8a42a7f)"
resolution: null
duplicate_of: null
---
Update issues-panel.js and pulls-panel.js compact nav rows (avatar-only profile icon, no author name, followed immediately by [icon N]); align issues-page.js and pulls-page.js wide rows with semantic review verdicts (no raw review count); unify issue-page.js and pull-page.js detail headers ([icon N comments] smooth conversation anchor + PR breakdown tooltip) and sticky bars ([icon N]); add tests/test_github_entity_presentation.py, DOM/Chrome tests, and arch docs.
