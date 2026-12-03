---
type: is
id: is-01m7p4c19n2bybj7mna4qgwean
title: "fdu-swap groundwork stack on the Python provider: updated to main 2026-11-30, held for follow-ups 4a-4e (switchover deferred)"
kind: epic
status: closed
priority: 1
version: 34
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
refs:
  - kind: other
    url: https://api.github.com/repos/jlevy/metabrowser/stacks/682
    title: "GitHub stack #682"
    at: 2026-11-20T23:48:44.126Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/520
    title: fdu provider groundwork overview
    at: 2026-11-20T23:49:36.818Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/975
    at: 2026-11-30T06:54:15.744Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/976
    at: 2026-11-30T06:54:17.021Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/981
    at: 2026-11-30T08:21:11.230Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/982
    at: 2026-11-30T08:21:12.634Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/983
    at: 2026-11-30T08:21:14.066Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/984
    at: 2026-11-30T12:11:57.922Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/985
    at: 2026-11-30T15:58:18.483Z
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
child_order_hints:
  - is-01m7p4c2tjmjska4ch21ved6rn
  - is-01m7p4c3r2wk28pqee4jfvch9m
  - is-01m7p4c4k114cvzxn6dafmpebm
  - is-01m7p4c5cbth29aj909fszft6g
  - is-01m7p4c682mk4m7s54ek2fke31
  - is-01m7p4c75cerj8mx3jyseranfe
  - is-01m7p4c811xftze81vrvjrp91h
  - is-01m7p4c8tzny1f6r62xncw0t2e
  - is-01m7p4c9paycffpk124cwhr189
  - is-01m8n7bbhcfw3a11r15wv5q2ay
  - is-01m8n7bcvxyjwf83vnx2186a6g
  - is-01m8n7bdv07sy0000dabvd59gv
  - is-01m8n7bf2008cajx375jcy7whr
  - is-01m8n7bg42m13t0veqd2anmskh
  - is-01m8nq7332y21ncwk9yvwy8b89
  - is-01m8p7ensc0ntk0y5f81e59htg
hold: null
hold_until: null
created_at: 2026-11-18T01:29:34.261Z
updated_at: 2026-12-03T08:07:51.283Z
started_at: 2026-11-18T01:29:34.982Z
closed_at: 2026-12-02T01:04:39.198Z
close_reason: "Superseded: jlevy/metabrowser#498-#520 (stack #682) closed unmerged on 2026-12-02 by the maintainer in favor of the rebuild plan in jlevy/metabrowser#1003; review findings remain on the closed PRs and the branches are kept."
resolution: null
duplicate_of: null
---
User request 2026-11-18: 'make sure everything is ready to merge incrementally ... the parts that are possible to merge incrementally with no real operational change (cleanups and refactors with the pure Python backend), and then make the switchover something we could delay for the next release.' Mode: merge-ready (review-and-merge-prs). The nine stack PRs (#498, #501, #502, #503, #507, #508, #518, #519, #520) add no fdu provider, flag, or extra; the switchover (mb-urh5 thin adapter + experimental flag + extra, mb-e9uw macOS preference, and any default change) stays out of this release.

## Notes

2026-11-20 audit: All nine stack PRs (#498, #501, #502, #503, #507, #508, #518, #519, #520) are still open drafts, so their beads stay in progress. Nothing here is done until they merge.

2026-11-20 continuation: formally linked and verified GitHub stack #682 from main (#498 → #501 → #502 → #503 → #507 → #508 → #518 → #519 → #520). All nine original heads and draft states were preserved. The top PR now has the cross-stack overview and the original layer 3c description. Remaining landing work includes #498’s conflict with current main, fresh verification of #498 and #508 after older red checks, and resolving the open recovery and terminal-failure decisions in #519 and #520. The native provider, optional extra and macOS preference stay deferred.
