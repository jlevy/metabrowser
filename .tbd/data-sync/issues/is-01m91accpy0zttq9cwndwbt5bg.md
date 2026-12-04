---
type: is
id: is-01m91accpy0zttq9cwndwbt5bg
title: Place unconfirmed session origins in the right-hand roster column
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T20:06:57.357Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m912w1ajv9te17p6znvc993m
hold: null
hold_until: null
review: null
created_at: 2026-12-04T20:01:57.960Z
updated_at: 2026-12-04T20:33:16.744Z
started_at: 2026-12-04T20:05:12.091Z
closed_at: 2026-12-04T20:33:16.744Z
close_reason: "Implemented in stacked PR #1091 at d61ff1d2e. Chrome verified Files Overview disclosures, live updates while collapsed, two-column unconfirmed origins and bounded Conversation with structured JSON source on a large rollout."
resolution: null
duplicate_of: null
---
Keep two overview columns. Put rows with unconfirmed origin beside automated sessions under a subdued label, keeping the underlying origin unknown and reserving the left column for known human-started sessions.
