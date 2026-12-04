---
type: is
id: is-01m8z21dggyxv1pfh3x1n1vwr2
title: Refresh origin-backed revision lists when opened and show shared operation state
kind: bug
status: in_progress
priority: 2
version: 5
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T00:17:19.289Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01m8z718917xseqhk72184g3n8
hold: null
hold_until: null
created_at: 2026-12-03T22:57:40.879Z
updated_at: 2026-12-04T00:39:01.637Z
started_at: 2026-12-03T22:58:01.623Z
---
Entering the Files chooser's origin-backed Tags or Remotes list must request real asynchronous fresh origin data, deduplicate in-flight work, preserve cached rows and polling bounds, and use shared progress/failure UI with compact timestamp freshness instead of the normal ready-state explanatory paragraph. Preserve local/mirror ref/filter and typed failure/cancellation behavior; cover the exact production controller with focused browserless sessions and goldens. Separate from CLI 0.17.0 release verification.

## Notes

PR: https://github.com/jlevy/metabrowser/pull/1066 (unmerged).
Current reviewed head: 51229f01a42fc1586d1f5e378ea6b1504f60a81d.
Current source tree: f5c2d355dbbc9652097aba7ba75f089d0e2b86fe.
Standard PR CI: https://github.com/jlevy/metabrowser/actions/runs/47237063783 (pending).
Exact-tree full make verify: https://github.com/jlevy/metabrowser/actions/runs/47237206068 (pending), diagnostic driver dd4d8f7513ad6b1dbceeeddd7f3a7e2b30d5b920.
Review B: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181084274.
B1 tracked as mb-bsj5; B2 tracked as mb-26hp; review parent mb-s6ch.
Local evidence at this runtime head: five deterministic read-boundary/quiet-promotion tests pass; all 14 source-controller golden commands pass; exact parity checker passes (96 covered routes, 5 exempt, 20 kinds, 369 functional aspects); Ruff/Biome and changed production-route/quiet-test type checks pass.
Independent exact-head Astra follow-up confirms B1/B2 resolved. Metabrowser validates all 8 published guide steps and all 17 reference occurrences as ready, with no authoring warnings.
Await exact-head CI/full verification before closing review beads and publishing marked dispositions. No merge is authorized in this task.
