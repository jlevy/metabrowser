---
type: is
id: is-01m93n1aqn1a2tapqwt7pw4tza
title: Trace macOS Source opening through response, WebKit tasks and paint
kind: task
status: in_progress
priority: 1
version: 10
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47488914324/artifacts/15919744205
    title: Timed real production Source open diagnostic
    at: 2026-12-05T17:47:50.115Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
hold: null
hold_until: null
created_at: 2026-12-05T17:46:38.709Z
updated_at: 2026-12-05T21:50:50.097Z
started_at: 2026-12-05T17:47:48.974Z
---
Account for seven Source failures in exact native qualification, keeping the minified and 16 MiB opening findings distinct from low-duration scroll and older Load more gutter work (mb-dl7d). Reuse real-source phase and async-order archives. Trace request, response completion, callback dispatch, decode, renderer work, layout and frame. Establish a plausible fix from attributed time and confirm on a prospective fixed independent host/pair design.

## Notes

2026-12-05 Source request join contract prepared for the exact stock minified fixture. It joins request identity, complete ASGI body dispatch, the application return and a bounded browser/server clock alignment. The offline receipt reproduced with two synthetic joins, 30 refusals and two pinned historical captures lacking required evidence. Host capture and overhead remain open. Evidence under .bench/cli-0170-final-user-review/native/source-request-join.

2026-12-05 independent review found v1 accepted duplicated request IDs and the deferred reporter cannot guarantee an outgoing tag on the first stock Source request. V2 requires global server ID uniqueness and tests a response-only resource timing marker instead. 40 offline refusals replay exactly. The in-process dispatch test retains first and final data, terminal send and application return as separate endpoints. Actual WK exposure, process and document ownership, clock bounds and observer cost remain open.

Local WebKit 21624.2.5.11.8 on macOS 26.5.2 exposed the exact response-side marker in ResourceTiming once for one early same-origin synthetic GET, in a fresh nonpersistent view. Manifest cc19483c0260c90c8766a50f70e9d32bd4838e4e53d2267d660932d55e97698b. Marker capability confirmed, stock Source ownership and timing unqualified.

Stock Source admission preflight replays byte for byte and proves the exact installed wheel contains none of the ten phase labels required by Source join V2. Manifest 93e6f2483a723b28dabdd2e120312a7b975a614207927d1f765fef25a7d327be. First actual stock trial is marker, transport, window and ownership feasibility. Full attribution requires a phase-only derivative and authenticated browser/process/clock receipts.

Frozen Source marker supervisor V1 d76cbd55 passed the 23 offline refusal/cleanup cases. Independent review refused live use: requested port and approved binary identity must be bound, PID birth must survive reuse safely, foreground/engine and within-domain record ordering must hold, and extra partial stdout must refuse. V2 is underway. No source timing, host launch, or release change.

Supervisor V2 c30e816a passes 33 offline refusal and 8 listener cases. The exact source inputs rebuilt; binary f2b32a3d is retained with static provenance manifest a5c28fd0 and differs from the discarded prior debug binary. Independent review and an explicit later pin are underway. The current console is locked with Low Power Mode. No native execution or timing admission.

Supervisor V3 7e409e7b independently passed 34 refusal and 8 listener fixtures and pins the retained, reviewed driver f2b32a3d. It explicitly refuses non-object JSON and retains stdout, cleanup and cell.json. The candidate is approved for one untimed feasibility cell when the exact matching foreground host is eligible; current local console is locked with Low Power Mode. No live native sample.
