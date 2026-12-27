---
type: is
id: is-01marras7rmvhxz6fr1k0qrabd
title: Carried pull requests answer filters on new columns as complete before they are known
kind: bug
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01mappv7gc272shfyqtxyqdfy0
hold: null
hold_until: null
review: null
created_at: 2026-12-26T08:43:59.096Z
updated_at: 2026-12-27T16:05:44.508Z
started_at: 2026-12-26T09:12:01.740Z
closed_at: 2026-12-27T16:05:44.508Z
close_reason: "Merged to main in Stack #1245 (#1251, #1254, #1255, #1256, #1257) at ed1b6733b982e95287f29d5397ccd0e514464de5 with all 5 layers 24/24 CI green (ci-ok) and independent reviews addressed."
resolution: null
duplicate_of: null
---
Found 2026-12-26 on main 05df6ab6b with real servers and the CLI, upgrading from 19312d51b and from v0.18.0. The version 9 columns are backfilled from projection-2 bodies, which lack milestone, assignees, review decision, comments and reactions, and _prepare_carried in pull_catalog.py keeps the checkpoint at done.all, so pull_list_route.py answers complete: true. Until a refresh rereads the list, milestone=v1.3 answers 0 of 24, assignee 0 of 25, review=approved 0 of 17, milestone=none 100 of 68, and sorts by comments or reactions fall back to number order. metab api and an idle server never correct it. Expected: complete is false from the carry until the row projection is current. After one refresh every filter equalled the truth (about 1 s for 102 pulls, 35 s for 1,200 at 2.5 s a page).
