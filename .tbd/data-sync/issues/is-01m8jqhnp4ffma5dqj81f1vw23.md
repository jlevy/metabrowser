---
type: is
id: is-01m8jqhnp4ffma5dqj81f1vw23
title: Run hosted full verify for exact native baseline 5038f146
kind: task
status: in_progress
priority: 1
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-29T04:03:26.019Z
updated_at: 2026-11-29T04:08:58.697Z
started_at: 2026-11-29T04:03:32.465Z
---
Launch one isolated verification-only branch that runs the trusted single full make verify job against exact source5038f146f906f270720bf8c3e852fe06a29f50d1. No comparison job, main/native source/tag/release changes or publication. Verify hosted exact checkout and complete full-gate evidence, retain durable logs and report run ID immediately.

## Notes

Hosted full gate launched as run46223183449 attempt1, job141222260669: https://github.com/jlevy/metabrowser/actions/runs/46223183449 . Exact checkout source is5038f146f906f270720bf8c3e852fe06a29f50d1. Verification-only branch codex/native-floor-exact-verify-5038f14, workflow head f53d0b82ce1181b1f61dec5716908a5e3bce2566. New isolated external worktree /Volumes/spud-ext2/worktrees/metabrowser-native-floor-exact-verify-5038f14. Sole verify job exactly equals trusted3e404a0ed2fcc2a8add178d9da9cedbd6d4fd2d4 job under YAML BaseLoader comparison; changed only name, push trigger branch and source pin. Local diffcheck and normal precommit passed. No comparison job, PR, main/native/tag/release mutations. Awaiting full make verify conclusion and durable log capture.
