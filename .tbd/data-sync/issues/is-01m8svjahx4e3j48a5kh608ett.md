---
type: is
id: is-01m8svjahx4e3j48a5kh608ett
title: GitHub stack navigation stays loading when member refresh does not start
kind: bug
status: closed
priority: 1
version: 11
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1023
    at: 2026-12-02T22:44:46.981Z
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m7wysf407hkpj5n35r533gzc
child_order_hints:
  - is-01m8wd8s1yd4pde800sf82mzmc
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-02T23:16:58.315Z
created_at: 2026-12-01T22:28:22.713Z
updated_at: 2026-12-02T23:16:58.315Z
started_at: 2026-12-01T22:28:45.969Z
closed_at: 2026-12-02T23:16:58.313Z
close_reason: null
resolution: null
duplicate_of: null
---
First opening a stack’s changed files leaves cold member requests in an automatic no-op refresh loop. Load missing members using the same rules as the stack page and terminate waiting when further background work cannot yield a comparison.

## Notes

Live diagnosis: a 22-member stack with 9 pending and 0 fetching looped about once per second because automatic refresh returned HTTP 200 not_cached. Native WebKit fetched all 9 cold members and rendered changed files in place. The final installed candidate rendered 43 cached rows in 0.72 seconds. Astra reproduced and confirmed fixes for canceling unsent requests, waking upon a free slot, standing idle after capacity refusal, and ordering late refusals and comparison reads. The development app and Trading server were restarted on the patched runtime and verified with zero pending. Focused Chrome tests, stack/event-log tests, browserless golden, and strict browser TypeScript passed.

Review follow-up: commit 30201e17df5e7fea1b68fbef4d59240c3dd3ac86 on PR #1023 fixes the confirmed stalled refresh acknowledgement and failed-row Retry paths. Retry retains the failed operation, including when a late acknowledgement arrives; only a pending member admission can synthesize an admission failure. Stack GETs have owner cancellation plus a child metadata deadline. A sent POST uses its own deadline, so closing stops only unsent asks; a lost acknowledgement retains the observation grace for a possibly admitted job. Comparison downloads keep the original owner signal and no metadata deadline.

The immediate-Retry, late-acknowledgement, and missing-deadline assertions failed before their fixes and pass now. The production session also confirms later idle reads settle to Retry, server-admitted work remains observable, closing cancels a comparison download, and a slow comparison outlives metadata deadlines. Validation at this revision: 19 focused tests, 12 golden blocks, all three browser type configurations, exact formatting, and full lint-check passed. The preceding pushed head passed hosted CI; new-head CI and final independent review remain pending. No merge or deployment performed.
