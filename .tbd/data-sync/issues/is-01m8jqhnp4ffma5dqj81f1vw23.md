---
type: is
id: is-01m8jqhnp4ffma5dqj81f1vw23
title: Run hosted full verify for exact native baseline 5038f146
kind: task
status: closed
priority: 1
version: 4
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-29T04:03:26.019Z
updated_at: 2026-11-29T04:41:05.531Z
started_at: 2026-11-29T04:03:32.465Z
closed_at: 2026-11-29T04:41:05.530Z
close_reason: "Exact hosted full make verify succeeded on first attempt for source 5038f146f906f270720bf8c3e852fe06a29f50d1. Run 46223183449, job 141222260669, workflow head f53d0b82ce1181b1f61dec5716908a5e3bce2566, duration 33m06s, all steps and cleanup successful: https://github.com/jlevy/metabrowser/actions/runs/46223183449 . Own job log proves exact full checkout SHA and literal make verify. Unit 11209 passed/72 allowed skips/1 xfailed; serial 78 passed/1 allowed skip; Chrome 93 passed with 89 starts/0 start failures; golden 167 files/1234 commands all passed; locked npm audit 0 vulnerabilities and Python 70 packages clean; sdist and wheel plus isolated installed-wheel CLI/API smoke passed for source-built 0.15.0.dev8+5038f14. Durable log/workflow/run/checksum manifest: /Volumes/spud-ext2/worktrees/metabrowser-chip-readiness/attic/native-floor-hosted-verification-5038f146/manifest.json, SHA256 5b5c213bde75cda8a2271f9d435db7dcd8b565c19a2bbd137dcb06a7a4fb413d. Only a fresh verification-only branch/workflow was authored; no PR, comparison job, main/native/tag/release changes or publication."
resolution: null
duplicate_of: null
---
Launch one isolated verification-only branch that runs the trusted single full make verify job against exact source5038f146f906f270720bf8c3e852fe06a29f50d1. No comparison job, main/native source/tag/release changes or publication. Verify hosted exact checkout and complete full-gate evidence, retain durable logs and report run ID immediately.

## Notes

Hosted full gate launched as run46223183449 attempt1, job141222260669: https://github.com/jlevy/metabrowser/actions/runs/46223183449 . Exact checkout source is5038f146f906f270720bf8c3e852fe06a29f50d1. Verification-only branch codex/native-floor-exact-verify-5038f14, workflow head f53d0b82ce1181b1f61dec5716908a5e3bce2566. New isolated external worktree /Volumes/spud-ext2/worktrees/metabrowser-native-floor-exact-verify-5038f14. Sole verify job exactly equals trusted3e404a0ed2fcc2a8add178d9da9cedbd6d4fd2d4 job under YAML BaseLoader comparison; changed only name, push trigger branch and source pin. Local diffcheck and normal precommit passed. No comparison job, PR, main/native/tag/release mutations. Awaiting full make verify conclusion and durable log capture.
