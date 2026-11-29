---
type: is
id: is-01m8m4qd8aq33ys8vjaz80rn2n
title: Make Values row indentation consistent at every depth
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T17:12:59.913Z
updated_at: 2026-11-29T17:13:18.992Z
started_at: 2026-11-29T17:13:18.978Z
---
Nested Values cells replace the base inset, making the first level much shallower than later ones. Add the shared tree indentation per level to the ordinary cell padding and keep page controls aligned with their rows.
