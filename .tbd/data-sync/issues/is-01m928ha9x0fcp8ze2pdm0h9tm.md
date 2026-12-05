---
type: is
id: is-01m928ha9x0fcp8ze2pdm0h9tm
title: Exercise registered legend-row delivery in the treemap resize session
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/done/plan-2026-11-22-treemap-canvas-granularity.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1102#pullrequestreview-6200578581
    at: 2026-12-05T04:56:01.314Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1102#pullrequestreview-6200636890
    at: 2026-12-05T04:56:01.315Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47480556928
    at: 2026-12-05T04:56:01.315Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m849sm0qja52cpa08ea7p6r9
hold: null
hold_until: null
review: null
created_at: 2026-12-05T04:48:56.636Z
updated_at: 2026-12-05T05:30:38.855Z
started_at: 2026-12-05T04:50:38.377Z
closed_at: 2026-12-05T05:30:38.854Z
close_reason: "Merged #1102 at ae215d74. Independent follow-up confirmed the exact test rejects a missing legend-row registration, and the three sessions, exact legend golden and CI passed."
resolution: null
duplicate_of: null
---
Review A1 on #1102 found that the fake observer delivered callbacks without proving that the legend row was registered. Model parentElement and deliver events only to explicit observed targets so the clamped stationary-pointer scenario exercises production wiring.
