---
type: is
id: is-01m8m5xayrq1xs9sa4n4a003md
title: Use shared weights for structured keys and values
kind: task
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/961
    at: 2026-11-29T17:37:43.980Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:33:42.743Z
updated_at: 2026-11-29T17:37:44.482Z
started_at: 2026-11-29T17:34:23.972Z
---
Keep the shared syntax palette while making typed scalar values bold and mapping keys regular in YAML and JSON Values and Tree. Use the existing design-system weight tokens.

## Notes

The design system defines normal 400, medium 500 and bold 700. Values and Tree use the existing normal token for keys and bold token for scalar values. Chrome confirmed the two weights and matched all five type colors in JSON and YAML. The earlier assertion reproduced 400 for every type before the change.
