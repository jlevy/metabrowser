---
type: is
id: is-01m8wg661gzzk60gt5rmv6r2r5
title: Make navigation metadata waits and retries terminate by construction
kind: bug
status: closed
priority: 1
version: 11
spec_path: docs/project/specs/active/plan-2026-12-02-operational-logging-and-status.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1021
    at: 2026-12-02T23:11:17.289Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1024
    at: 2026-12-02T23:43:08.984Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-03T01:11:30.334Z
created_at: 2026-12-02T23:07:13.839Z
updated_at: 2026-12-03T01:11:30.334Z
started_at: 2026-12-02T23:07:14.606Z
closed_at: 2026-12-03T01:11:30.333Z
close_reason: null
resolution: null
duplicate_of: null
---
A request that cannot settle must release the visible loading state and any shared work queue. Give ordinary interactive metadata and refresh acknowledgements a shared bounded transport policy, preserve the ownership of existing server work and large comparison reads, and retry the failed operation. Cover real transport abort, cached data, queued work, and Retry with production-controller replays.

## Notes

Published lower draft #1024 in formal stack #1026 at c17ad68b821b45a9b74f4df954239d467567d11b, based on main ff8e2b24b1878c4efa9420bd0d36a9abff6328a2. Upper #1025 at fbd5c672edc8dead66dff1602dca8acf7db879ab holds the separate deliberate PR-record policy (mb-3x02). Official gh-stack rebase and submit preserved the lower/upper dependency; the upstream conflict was only the shared Pulls session, retaining both operational status/visibility and real request-policy injection.

Named GitHub metadata and acknowledgement policies use the shell's public mb.errors primitive. Covered PR Files, stack metadata/admission replies, row readiness, ordinary Pulls windows/refresh, and shared stacks catalog reads/refresh. Readiness waits are owner-cancellable before claiming; claims and demand are recomputed after comparison quiet. Lost serial stack acknowledgements pause subsequent admissions until observed or explicitly retried. Large comparisons retain their own lifetime.

Negative controls: the production operational session failed against 30201e17 with PR Files still loading after expiry; a real-keep/two-lane replay retained a readiness claim after disposal and sent no GET. Catalog replay failed against fecdd1553 with polling ownership retained. Current replays settle those waits, retain visible content, repeat the failed operation on Retry, and preserve admitted work ownership. These structural regressions are not asserted to be the sole cause of any historical native symptom.

Validation after upstream integration: 32 focused Python tests passed across file-tree, Pulls-panel, readiness, and stack-design sessions; four affected golden files passed all 18 commands. Full make -o install lint-check passed at a7a6c8c0. The final three-line Chrome fixture dependency wiring then passed the exact previously failing file-row Chrome test and normal pre-commit Biome plus all three browser type projects. The central fixture executes actual request-error.js; the Chrome fixture now does too. An old upper golden expectation was corrected on that upper layer and exercised through actual Retry.

Lower guided review: all 7 steps and 18 references ready at final pins through metab. Top description also carries the five-step whole-stack guide. Final CI runs are 47001744223 (lower) and 47001755591 (upper), pending completion. Publication excluded only the repeated pre-push quality hook under the targeted-plus-full-lint draft instruction, avoiding a shared dependency reinstall; hosted CI remains the full validation gate. No merge or production deployment performed.

Final layer correction: six existing SDK dependency lines for the header, timeline, and title-prefix Chrome fixtures moved from upper to lower so each layer is independently valid. All 15 affected Chrome cases passed; Biome checked all three files and all three browser type projects passed. The resulting upper tree is identical to 8b88670851f12b1476e3a7894b17dd5a3771ecbd, whose hosted run 46999633911 succeeded. Final guides are ready: lower 7 steps/18 refs, upper 4/9, whole stack 5/14. Current exact-head runs 47001744223 and 47001755591 use the full matrix because main run 46997830716 at ff8e2b24 is red; no merge until their qualifying ci-ok verdicts and review.

Final hosted result: lower run 47001744223 at c17ad68b821b45a9b74f4df954239d467567d11b and upper run 47001755591 at fbd5c672edc8dead66dff1602dca8acf7db879ab both completed success across the full interpreter matrix. Their ci-ok jobs 143910711820 and 143913748614 each state main-red run=46997830716 head=ff8e2b24b1878c4efa9420bd0d36a9abff6328a2 tested=yes. Guides are validated at those exact heads. Final review and merge remain with the parent agent, including a fresh latest-main gate check. No production deployment or merge performed by this agent.
