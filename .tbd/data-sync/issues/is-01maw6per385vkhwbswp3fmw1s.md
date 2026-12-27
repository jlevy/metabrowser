---
type: is
id: is-01maw6per385vkhwbswp3fmw1s
title: "Flake: test_source_link_reports_fetch_failed_when_its_refresh_fails_offline gets 200 for 202 when a refresh runs first"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-27T16:52:44.930Z
updated_at: 2026-12-27T16:52:44.930Z
---
Seen once: CI push run 52137430744 on main 59012815e, job `unit (3.14t, 1/2)`, 1 failed and 7,440 passed. The same job passed on the two main merges before it (0da69c9df, ed1b6733b), and 59012815e changed documents, comments and a link, so the test races.

tests/test_github_serve.py:555, `test_source_link_reports_fetch_failed_when_its_refresh_fails_offline`, asserts 202 for the first `{"fetch": true}` ask after the origin is moved back and `later` is pushed to it. It got 200: the mirror already had the branch.

Probable cause, not reproduced: a refresh the server started by itself (a retry after the failed one, or a freshness check) fetched the branch between the push and the ask. 200 is then a right answer, so the test is what to correct. Look first at which automatic refresh can run there; hold it in the test, or have the test accept a link that already resolves and assert only the end state, which its last request does.
