---
type: is
id: is-01m8wggq6p0zf88rw826d9v8rd
title: Bound shell index and source status waits through shared operations
kind: bug
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1024
    at: 2026-12-02T23:43:09.362Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-03T01:11:30.351Z
created_at: 2026-12-02T23:12:59.092Z
updated_at: 2026-12-03T01:11:30.351Z
started_at: 2026-12-02T23:13:00.020Z
closed_at: 2026-12-03T01:11:30.351Z
close_reason: null
resolution: null
duplicate_of: null
---
The index-progress status poll retains its in-flight guard if one response never settles. A production-function replay starts one request and refuses the next poll while the first is unresolved. Source freshness has related owned polling and admission waits. Bound small status operations through the shared lifecycle, keeping root enumeration, shared imports, and live streams in their distinct lifecycles. Demonstrate deadline, owner disposal, another poll or retry, and existing status rendering without expanding the startup load budget.

## Notes

Implemented in lower guided draft #1024, formal stack #1026, final head c17ad68b821b45a9b74f4df954239d467567d11b. The documented mb.errors.waitForSignal and withRequestDeadline primitive settles abandoned observers without owning shared work. Shell index-progress and source-freshness use it; GitHub metadata policies consume the same implementation. Source enumeration, large comparisons, and streams retain their distinct lifetimes.

Full lint and the eager-script transfer budget pass after integration with current main. Production browserless sessions and golden transcripts cover ignored transport cancellation, late rejection, disposal, another poll/retry, and retained rendering. The same-source fixture is used by GitHub controller replays, with the final file-row Chrome harness now loading the actual core helper too. Final hosted lower run 47001744223 is pending; the exact guide is validated. No merge or deployment performed.

Final layer correction: six existing SDK dependency lines for the header, timeline, and title-prefix Chrome fixtures moved from upper to lower so each layer is independently valid. All 15 affected Chrome cases passed; Biome checked all three files and all three browser type projects passed. The resulting upper tree is identical to 8b88670851f12b1476e3a7894b17dd5a3771ecbd, whose hosted run 46999633911 succeeded. Final guides are ready: lower 7 steps/18 refs, upper 4/9, whole stack 5/14. Current exact-head runs 47001744223 and 47001755591 use the full matrix because main run 46997830716 at ff8e2b24 is red; no merge until their qualifying ci-ok verdicts and review.

Final hosted result: lower run 47001744223 at c17ad68b821b45a9b74f4df954239d467567d11b and upper run 47001755591 at fbd5c672edc8dead66dff1602dca8acf7db879ab both completed success across the full interpreter matrix. Their ci-ok jobs 143910711820 and 143913748614 each state main-red run=46997830716 head=ff8e2b24b1878c4efa9420bd0d36a9abff6328a2 tested=yes. Guides are validated at those exact heads. Final review and merge remain with the parent agent, including a fresh latest-main gate check. No production deployment or merge performed by this agent.
