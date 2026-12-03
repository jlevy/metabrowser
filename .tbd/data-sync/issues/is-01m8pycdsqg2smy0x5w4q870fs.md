---
type: is
id: is-01m8pycdsqg2smy0x5w4q870fs
title: Use Metabrowser’s own diagnostics and browsing from native Settings
kind: epic
status: in_progress
priority: 2
version: 18
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-01T11:09:02.557Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T01:14:27.083Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
child_order_hints:
  - is-01m8pyceqgc5btd5wxx0ypnwm3
  - is-01m8pycf88x2xzva360qamnm8t
  - is-01m8pycfyw0ypjqfehb5nnmrgv
  - is-01m8pycghca8kphxmj16wm6chh
  - is-01m8pysqq8j8hc77hrskx26zft
  - is-01m8qb5rxba9z6xscfsj9vkx7s
  - is-01m8qb5xz4hkhxdscbc3t79q31
  - is-01m8t3q4sjxgm0jwb31pcc49gn
  - is-01m8t3q5rz2cqdzmdbdm65dqqc
hold: null
hold_until: null
created_at: 2026-11-30T19:19:51.862Z
updated_at: 2026-12-03T01:27:52.875Z
started_at: 2026-11-30T19:19:52.664Z
---
Make Setup and Check Setup a usable entry point for developers and agents. The CLI reports effective configuration, checked capabilities, feature impact, and actionable remedies. The native app runs the same Doctor and opens logs and built-in plugins in Metabrowser. Ship one guided PR and verify the rebuilt development app.

## Notes

Exact Setup commit b7b00651280d2c393abbc5c634b427c139cbc41f passed make verify,
including 11,386 parallel cases, 84 serial cases, 100 Chrome cases, all goldens, both
audits, built-distribution inspection and installed-wheel smoke.
The duplicate normal push gate timed out waiting for a rendered paragraph in the
unchanged Chrome typography probe tracked in mb-r266; the single case passed again in
11.98 seconds on the exact Setup commit.
A serialized ordinary push retry is waiting for stack status verification so both runs
do not contend.

The second exact ordinary push completed with 99 Chrome cases passing and a different
type-scale fixture timing out before any typography assertion (mb-vxt6). The exact same
fixture immediately passed alone.
Its failure overlapped the stack Chrome suite, so the next ordinary push is serialized
after the stack runner publishes or exits.

2026-12-03 native release-preparation stack: #1000 remains exact green draft
b254b186fbefe50199b834ea6caeca0c4ae6f271, independently cleared.
The reviewed focused Settings sizing/path adaptation is now formal child draft #1029
at64ce97941e7b44c0e43825db6b160d136ac45c7e in remote stack #1030. Exact child
primary+combined-stack CI 47008925217 attempt 2 and native 47008925055 passed.
The single matching mb-y7lw Chrome flake retried green without changes.
Layer and whole-stack guides pin the authoritative comparisons and resolve all
references. Both remain unmerged for coordinator review and platform hand checks; native
signing/notarization/published-CLI qualification are separate.
This stack does not block CLI 0.16.0.
