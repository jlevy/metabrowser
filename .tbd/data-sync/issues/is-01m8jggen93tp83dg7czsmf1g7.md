---
type: is
id: is-01m8jggen93tp83dg7czsmf1g7
title: Run hosted complete make verify for the exact CLI 0.14 release preparation source
kind: task
status: in_progress
priority: 1
version: 2
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T02:00:26.020Z
updated_at: 2026-11-29T02:00:53.146Z
started_at: 2026-11-29T02:00:53.145Z
---
Run the known successful verify job from workflow commit 7e7cda99c30d2b4d6fdd6c2109e3bd3247097154 against final release preparation source 4ee15b1c3c476efab1d5027ea33fe7136d2a542f. Use a new isolated external worktree and verification-only workflow branch; preserve the verify job, pin its checkout to the exact source, and remove comparison-only job/control input. The former ac917ef source was superseded before any launch; only CHANGELOG.md differs. Previous run 46209306621 had a successful verify job on shipping-runtime source62340bb757119ca3dbcd98cba552dc4aa174f7c9; new source has identical shipping code/tooling/dependency locks. No main changes, existing diagnostic-branch changes, merge, tag, release, or publication. Report the run ID immediately and wait for the complete exact result.
