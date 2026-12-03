---
type: is
id: is-01m8yfp68yq4xmdjzm0hmn9t9n
title: Distinguish Full source fallback from incomplete patches and expose recovery
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1047
    at: 2026-12-03T17:52:22.296Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47166921722
    at: 2026-12-03T17:52:22.297Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47168346277
    at: 2026-12-03T18:08:25.308Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47168442608
    at: 2026-12-03T18:08:25.309Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8yfp85r75j6tc64cx6841rf
parent_id: is-01m6f3n89kn7ztmfhrzswxnsgz
hold: null
hold_until: null
review: null
created_at: 2026-12-03T17:36:58.652Z
updated_at: 2026-12-03T19:33:48.758Z
started_at: 2026-12-03T17:37:27.487Z
closed_at: 2026-12-03T19:33:48.757Z
close_reason: "Merged #1047. Exact PR and full make verify passed. Confirmed the original diff’s three hunks are complete and recovery actions are available for real patch limits. Verified in the running preview."
resolution: null
duplicate_of: null
---
Reproduce the bounded Full source fallback separately from patch truncation. Explain which content is missing, provide one usable recovery action per state, and centralize the measured diff presentation limits. Preserve existing bounds and align selective configurability with the shared settings registry.
