---
type: is
id: is-01m8svjahx4e3j48a5kh608ett
title: GitHub stack navigation stays loading when member refresh does not start
kind: bug
status: in_progress
priority: 1
version: 9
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
review: pending
review_changed_at: 2026-12-02T22:44:50.634Z
created_at: 2026-12-01T22:28:22.713Z
updated_at: 2026-12-02T22:44:50.634Z
started_at: 2026-12-01T22:28:45.969Z
---
First opening a stack’s changed files leaves cold member requests in an automatic no-op refresh loop. Load missing members using the same rules as the stack page and terminate waiting when further background work cannot yield a comparison.

## Notes

Live diagnosis: a 22-member stack with 9 pending and 0 fetching looped about once per second because automatic refresh returned HTTP 200 not_cached. Native WebKit fetched all 9 cold members and rendered changed files in place. The final installed candidate rendered 43 cached rows in 0.72 seconds. Astra reproduced and confirmed fixes for canceling unsent requests, waking upon a free slot, standing idle after capacity refusal, and ordering late refusals and comparison reads. The development app and Trading server were restarted on the patched runtime and verified with zero pending. Focused Chrome tests, stack/event-log tests, browserless golden, and strict browser TypeScript passed.
