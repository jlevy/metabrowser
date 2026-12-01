---
type: is
id: is-01m8sx0bzp14pcae6w6ek91011
title: Measure cold stack comparison time separately from cached sidebar rendering
kind: task
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2026-11-26-post-load-performance.md
labels: []
dependencies: []
parent_id: is-01m8cs9g4mahf3x8f980tvt8e3
created_at: 2026-12-01T22:53:31.508Z
updated_at: 2026-12-01T22:53:31.508Z
---
An observed 22-member stack with nine uncached pull requests completed in about 48 seconds before per-slot readmission. The final installed candidate drew the cached changed files in 0.72 seconds. Measure cold admission, per-member GitHub and Git work, comparison construction, and warm paint separately with a reproducible fixture before changing the refresh budget.
