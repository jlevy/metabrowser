---
type: is
id: is-01m8qzcnvxxs6aw6s62p403y8t
title: Limit stack status Chrome requests to the fixture endpoints
kind: bug
status: closed
priority: 1
version: 7
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46578143103/job/142405816577
    at: 2026-12-01T04:56:59.827Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/998
    at: 2026-12-01T07:46:15.447Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-12-01T04:56:43.132Z
updated_at: 2026-12-01T08:22:04.676Z
started_at: 2026-12-01T04:56:59.456Z
closed_at: 2026-12-01T08:22:04.675Z
close_reason: null
resolution: null
duplicate_of: null
---
Main run 46578143103 at 8008980ab failed the new stack status Chrome scenario in chrome (3.14, 3/5). Every behavior assertion succeeded; the last assertion reported Fetch.continueRequest: Invalid InterceptionId on the defensive path for an unrelated request. The Fetch stack URL pattern contains an unescaped CDP wildcard question mark and can catch sibling routes that navigation cancels. Limit interception to the intended fixture routes and prove sibling requests take their normal path. Keep the production code and test assertions unchanged.

## Notes

Known Chrome test flake confirmed by controlled reproduction of the exact GitHub failure on main. Old CDP patterns intercepted the sibling stacks list and stack 71 and reproduced Fetch.continueRequest: Invalid InterceptionId in 72.37 s. Escaping the query delimiter and restricting matching to the exact test origin and stack 70 forms passed the same focused Chrome case in 69.81 s. Astra approved the test-only diff at blob 779ed70c469bf8e10e4e0b1654bd7341e8df8e70. All behavior assertions, test deadlines, and production files are unchanged. Restore a healthy main signal with at most one failed-job rerun while the permanent test fix verifies.

Permanent Chrome test repair merged in PR https://github.com/jlevy/metabrowser/pull/998 at main commit 5c6a004ca657c41f3c71e29eee3af41a0a8cf6cc. Exact local make verify and normal pre-push passed, published guide verified, and hosted PR checks passed after the separately tracked prefetch test flake retry. All 20 Chrome shards on the post-merge main workflow passed. Its sole test failure was a distinct prefetch unit assertion covered by mb-kthg, whose expanded repair is in verification.
