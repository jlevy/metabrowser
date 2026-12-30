---
type: is
id: is-01mb1rb8d9s0zdwj42vx2e2hr5
title: "Phase 1-2: Deterministic R1-R6 subsumption engine, anchored_now, and v2 multi-span Git paging"
kind: feature
status: closed
priority: 2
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
created_at: 2026-12-29T20:37:24.520Z
updated_at: 2026-12-30T01:38:29.757Z
started_at: 2026-12-29T20:39:14.569Z
closed_at: 2026-12-30T01:38:29.757Z
close_reason: "Merged in formal Stack #1307 (PRs #1304, #1305, #1306 -> b9be9fe)"
resolution: null
duplicate_of: null
---
Implement src/metabrowser/updates/subsumption.py (R1 Release->Tag, R2 PR Merged->Commit+BranchDeleted, R3 PR Opened->BranchCreated+InitialPush, R4 PR Closed->BranchDeleted, R5 Open-PR push context, R6 Stack Landed/Opened->Member PRs), grouped=1|0 + parent_event provenance, anchored_now + v2 span-continuation cursors in clump.py/composer.py/sources.py/routes.py, /api/updates/item type=event resolution, unit tests, and CLI API goldens.
