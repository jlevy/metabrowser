---
type: is
id: is-01m7kpnfbtzejh3redbeppejmp
title: "CI speed 3.2: path classes, so a documentation-only or macOS-only pull request runs lint, distribution, and the unit and golden jobs once (only if the owner wants them)"
kind: task
status: closed
priority: 3
version: 5
spec_path: docs/project/specs/archive/plan-2026-11-16-fast-ci.md
labels: []
dependencies: []
parent_id: is-01m7wysgm9rg3fdch55nst1wrn
review: null
created_at: 2026-11-17T02:51:34.649Z
updated_at: 2026-12-27T15:55:35.262Z
closed_at: 2026-12-27T15:40:35.626Z
close_reason: "Completed or superseded on origin/main by #499, #504, #669, #1031, #1151, #1157, #1165, and #1166 (plan-2026-12-23-fast-ci-and-release-engineering.md)."
resolution: null
duplicate_of: null
---
Phase 3 of plan-2026-11-16-fast-ci.md, Path Classes; needs the owner's answer to Q7. The plan job classes a pull request as light when every changed path is under docs/, apps/macos/, or .tbd/, or is a Markdown file at the repository root; main never uses classes. Of the last 150 merged pull requests, 13 changed only documentation and 11 only apps/macos and documentation. The classifier lives in devtools/ci_plan.sh with tests over path lists, ci-ok accepts the skipped jobs only for a light run, and devtools/check_ci.py holds main to the full set.

## Notes

2026-11-16: plan Q7 was not asked of the owner; this stays optional until it is.
