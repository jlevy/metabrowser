---
type: is
id: is-01m8zsactbkjvg3e7ggpsnd8b3
title: Fix Chrome link-card assertion when optional file size arrives after first paint
kind: bug
status: closed
priority: 1
version: 8
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47274734486/job/144845757567
    at: 2026-12-04T05:44:43.049Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1069
    at: 2026-12-04T05:50:35.210Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47276718475
    at: 2026-12-04T05:50:35.211Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47276751764
    at: 2026-12-04T05:50:35.211Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/25a02d2eb705794bbd11a85ae4fa87cb82795eab
    at: 2026-12-04T06:00:31.757Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1069#pullrequestreview-6184097010
    at: 2026-12-04T06:00:31.758Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
review: null
created_at: 2026-12-04T05:44:32.331Z
updated_at: 2026-12-04T06:00:32.427Z
started_at: 2026-12-04T05:44:42.696Z
closed_at: 2026-12-04T06:00:32.426Z
close_reason: "Merged verified test-only correction in #1069"
resolution: null
duplicate_of: null
---
Main CI run 47274734486 Chrome 3.14 shard 2/5 failed because firstRest asserted optional size on the initial card. The intended card contract displays the file destination at its tooltip deadline and can enrich after that. Verify whether metadata arrives and adapt the test to assert both states without weakening eventual enrichment or timeout checks.

## Notes

Test-only PR #1069 landed. Initial size-free tooltip at 552 ms was correct; the test now checks that first-rest identity/timing and no visible update, then asserts size on a later rest in both fixtures. Focused Chrome 2 passed; Astra found no new issue. Red-main PR CI 47276718475 passed the full matrix on all four interpreters, and ci-ok validated failed run 47274734486 head b1dd60bddb4372701800d5d777301b8b78828406 tested=yes.
