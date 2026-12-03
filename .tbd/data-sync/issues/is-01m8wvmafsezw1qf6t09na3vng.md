---
type: is
id: is-01m8wvmafsezw1qf6t09na3vng
title: Explain the repeatable browser interaction p95 miss in CLI 0.16.0
kind: bug
status: in_progress
priority: 1
version: 8
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47016891963
    at: 2026-12-03T02:28:58.304Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47020390652
    at: 2026-12-03T02:41:36.292Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47023777184
    at: 2026-12-03T02:58:07.113Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8qhwdxrsqcjym8wvahfv6na
hold: null
hold_until: null
created_at: 2026-12-03T02:27:11.480Z
updated_at: 2026-12-03T03:16:59.518Z
started_at: 2026-12-03T02:28:57.074Z
---
The exact 0.16.0 candidate at 541f4ddb measured browser interaction p95 of 32 ms versus the 0.15.0 control at 16 ms in exp-143 pair 6 and its registered same-order retry pair 8. Both put the candidate first and record a 16 ms median within captures. All candidate hard budgets pass. Stock backend rows, tallies and progress are equivalent. Compare the event delay, handler and presentation phases with exact-endpoint A/B and identical-wheel A/A on tagged installed artifacts. Report any scoped code-path cause and treat any remaining repeatable miss as a release hold until explained or explicitly accepted.

## Notes

Exp-144 run 47020390652 verified the same installed wheel hashes. Rounded p95 tied at 32 ms in both A/B orders. Exact control-to-candidate p95 was 30.925 to 32.394 ms and 30.894 to 29.467 ms. The same candidate wheel reproduced 16 to 32 ms rounded and 17.126 to 28.449 ms exact between A/A roles. Matched p95 handlers were below 0.2 ms, while most long endpoint time was presentation or input delay. Settled Overview was 1290 x 918 with 16 px root font and no README TOC or decorated links, placing the settled view beyond both breakpoints and showing no mounted link decorations. Preserve exp-143 unresolved and exp-144 diagnostic. One preregistered independent untraced A/B campaign with unchanged rules will cross-check release behavior; use its result with the two earlier records.

One independently preregistered ordinary repeat, exp-145 run 47023777184 at driver 6a6a866c5844155cf84f40a9e8c3a88ee57387a3, passed its frozen release comparison. Six matched browser pairs gave interaction p95 16→16, 16→16, 32→16, 24→16, 32→16, 32→32 ms. Its isolated TTFB crossing cleared the same-order retry. The five backend pairs retained exact ordered rows and tallies and passed timing/validity. Artifact 15680889196 ZIP SHA-256 776cfc1194e4a5b39febceba4e13a198bc522bd32b041b79b22a7b0d63f0b116, all 104 manifest members verified. Exp-143 stays unresolved, exp-144 diagnostic. The independent pass supports preparing the release with the original p95 uncertainty disclosed for one explicit owner decision alongside final exact SHA and notes. No additional unchanged campaign.
