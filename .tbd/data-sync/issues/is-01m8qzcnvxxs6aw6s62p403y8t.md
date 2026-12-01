---
type: is
id: is-01m8qzcnvxxs6aw6s62p403y8t
title: Limit stack status Chrome requests to the fixture endpoints
kind: bug
status: in_progress
priority: 1
version: 3
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46578143103/job/142405816577
    at: 2026-12-01T04:56:59.827Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-12-01T04:56:43.132Z
updated_at: 2026-12-01T04:56:59.827Z
started_at: 2026-12-01T04:56:59.456Z
---
Main run 46578143103 at 8008980ab failed the new stack status Chrome scenario in chrome (3.14, 3/5). Every behavior assertion succeeded; the last assertion reported Fetch.continueRequest: Invalid InterceptionId on the defensive path for an unrelated request. The Fetch stack URL pattern contains an unescaped CDP wildcard question mark and can catch sibling routes that navigation cancels. Limit interception to the intended fixture routes and prove sibling requests take their normal path. Keep the production code and test assertions unchanged.
