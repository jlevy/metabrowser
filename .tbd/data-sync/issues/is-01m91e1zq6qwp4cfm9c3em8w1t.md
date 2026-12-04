---
type: is
id: is-01m91e1zq6qwp4cfm9c3em8w1t
title: Repair archived release-note links after CLI changelog assembly
kind: bug
status: closed
priority: 1
version: 8
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47423498236
    at: 2026-12-04T21:09:04.140Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1097
    at: 2026-12-04T21:09:04.141Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47429613156
    at: 2026-12-04T21:34:28.553Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1097#pullrequestreview-6197153559
    at: 2026-12-04T21:34:28.557Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47439133825
    at: 2026-12-04T22:33:36.219Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T21:06:11.301Z
updated_at: 2026-12-04T22:33:36.589Z
started_at: 2026-12-04T21:06:34.250Z
closed_at: 2026-12-04T22:33:36.588Z
close_reason: "Merged as b4f4eb553f via #1097. Exact green CI 47429613156 tested the failed main head, the landed tree matched that tested merge, and all four formerly failing unit shards passed. Main post-merge CI 47439133825 started."
resolution: null
duplicate_of: null
---
Main CI run https://github.com/jlevy/metabrowser/actions/runs/47423498236 fails docs relative-link and experiment-storage checks because release assembly removed changelog.d/mb-6ai1.md still linked by the exp-151 archive. Redirect exp-151 and incoming exp-152 to the assembled 0.17.0 changelog; merge current main into PR #1097 and retain exp-152 full verifier completion without clearing its independent performance hold.

## Notes

Correction e080db5e11fd764d1f36b8762f9e0e4b52502786 pushed and follow-up D approved. All 390 targeted documentation tests and the isolated real parity test passed; lint passed before the local parallel suite was interrupted under high system load and constrained disk. Invoked LEFTHOOK_EXCLUDE=quality only for the correction push under the tbd local-only fallback. GitHub full validation 47429613156 is mandatory before merge. Restored the original editable Python and locked Node dependencies. Verified all three guided review steps through the installed metab CLI.
