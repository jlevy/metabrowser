---
type: is
id: is-01m8m5rxd64657vk0cesy8j4wh
title: Validate uniform layouts in guided pull request and stack reviews
kind: task
status: closed
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-11-24-guided-review-groups.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1027
    at: 2026-12-02T23:56:44.363Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m8806zrnxn9jwj89hffd2yv7
hold: null
hold_until: null
review: null
created_at: 2026-11-29T17:31:17.794Z
updated_at: 2026-12-03T02:05:28.618Z
started_at: 2026-11-29T17:31:19.094Z
closed_at: 2026-12-03T02:05:28.618Z
close_reason: "Reviewed exact #1027 head 952c59a6 passed hosted CI 47000757218. Linked authoring guidance and scan warnings remain advisory and older mixed guides remain readable. Merged at 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7 after main run 47014204196 attempt 2 completed green."
resolution: null
duplicate_of: null
---
Keep published unmarked flat and mixed guides readable. Let authors opt in to a flat or fully grouped layout using collection schema validation in both fences. Align the format and skill examples, test both layouts and legacy compatibility, and demonstrate the layout on the existing Trade Runner review.

## Notes

Draft #1027 implements a non-blocking mixed_grouping advisory for pull and stack guides, with mixed publications remaining readable. Exact 952c59a removes old singleton advice across the canonical skill and public/active docs, replaces the mixed stack template, and regression-checks template uniformity. Astra cleared the follow-up. 210 initial policy tests, 92 golden commands, full lint, and 60 final skill checks passed. Exact hosted CI and merge gate remain.

Exact full hosted run 47000757218 succeeded on 952c59a. Published Astra review and marked #1027 ready. It awaits the current main gate.
