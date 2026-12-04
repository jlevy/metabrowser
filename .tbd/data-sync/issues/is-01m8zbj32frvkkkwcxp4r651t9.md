---
type: is
id: is-01m8zbj32frvkkkwcxp4r651t9
title: Make Git ref freshness and memo admission one observation
kind: task
status: closed
priority: 2
version: 10
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T02:02:15.485Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/365cd888b7c58775b2ebe377de26e9d60d94e5e4
    at: 2026-12-04T02:02:15.487Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6181928222
    at: 2026-12-04T02:04:44.590Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47248214684
    at: 2026-12-04T02:04:44.591Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/579dde42ec7c75a0e1bab80c3e3d32438e282f91
    at: 2026-12-04T02:15:57.929Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182028646
    at: 2026-12-04T02:15:57.930Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47249882240
    at: 2026-12-04T02:15:57.930Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/65ea80cf3373a70337046cc2d6d02d1064650d2f
    at: 2026-12-04T04:04:42.620Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z21dggyxv1pfh3x1n1vwr2
hold: null
hold_until: null
review: null
created_at: 2026-12-04T01:44:04.430Z
updated_at: 2026-12-04T04:04:45.810Z
started_at: 2026-12-04T01:44:29.176Z
closed_at: 2026-12-04T04:04:45.807Z
close_reason: "Merged #1066 at verified exact tree after all tbd review and pre-merge CI gates passed"
resolution: null
duplicate_of: null
---
Use one checkout/mirror read boundary to bind Git ref rows, origin fetch metadata, and memo eligibility. A read that crosses a change must never claim a newer completion for older rows or enter the memo under a mismatched generation. Represent read uncertainty separately from actual refresh activity. Reuse existing Git ref fingerprints, HTTP memoization, request deadlines, and shared operational status where they apply. Keep release remediation and broad refresh abstractions independent.

## Notes

Metabrowser PR #1066 pins the structural fix at 579dde42ec7c75a0e1bab80c3e3d32438e282f91, with verified Git tree e3630453a9455d5ede19678fa391e6efd9da2b03. Checkout and mirror listing publication share observed_answer. The same captured ref state gates row and HEAD reads, recorded default branch, and age. The refresh coordinator reports actual running work. After repeated crossings the chooser retains its last complete listing and retries the GET only for its current request owner.

Hosted CI on the intermediate head exposed three scenarios: Git's answer for an indirect .git pointer, an idle polling read crossing a genuine ref movement, and a test still mocking the separate default accessor. The final exact-tree update uses Git itself for checkout identity, verified under the captured ref state, and preserves shared identity cache rediscovery. It keeps the lightweight Working Tree route Git-free. The browser recovery and prior privacy tests remain in place.

Astra round E: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182028646. On the final tree, 155 targeted checkout, mirror, ref, and Git identity tests passed, as did pre-commit hooks. The production Metabrowser CLI reports all seven guided steps and 21 anchors ready at exact head. Final hosted validation: https://github.com/jlevy/metabrowser/actions/runs/47249882240. The locked DOMPurify advisory in mb-eb0l still holds merge.

Final CI completed on 579dde42ec7c75a0e1bab80c3e3d32438e282f91. All 18 applicable jobs other than lint and the aggregate verdict passed, including the full unit, Chrome, golden and serial, admitted-Git, and distribution checks. The lint job failed the locked npm audit on GHSA-hrxw-jjj6-2g2j. The aggregate verdict explicitly named lint as the sole failed prerequisite. PR #1066 and this bead remain open until the required gate can pass.
