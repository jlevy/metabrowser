---
type: is
id: is-01m8pycdsqg2smy0x5w4q870fs
title: Use Metabrowser’s own diagnostics and browsing from native Settings
kind: epic
status: closed
priority: 2
version: 20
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
review: null
created_at: 2026-11-30T19:19:51.862Z
updated_at: 2026-12-03T06:13:24.895Z
started_at: 2026-11-30T19:19:52.664Z
closed_at: 2026-12-03T06:13:24.894Z
close_reason: "Unified Setup and actionable native Doctor shipped in #1000, atomic merge d0e2e37, with reviewed lifecycle and safe command guards. Published runtime qualification passed."
resolution: null
duplicate_of: null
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

2026-12-03 native stabilization refresh: formal stack #1030 preserves both reviewed layers on approved main ad378b05b2186b7449e99bb79e05de29208fed1e. PR #1000 is a7620203c26db63469589dc98d154897c8024afe (tree b107c22e00996e8e424eb1af595ad6e62f60f7ca), PR #1029 is 31bbe84c45be8206257496bc61d603cb437ef0cc (tree b0a86c0781ed1bab5d972d5ec5714537f288205d). Both trees equal clean integrations of preserved b254/64ce with the approved main; an explicit parent commit retains eligibility/cancellation and safe-copy repairs omitted by ordinary merge-history rebasing. Original refs remain backed up.

Exact general CI passed for both refreshed heads: https://github.com/jlevy/metabrowser/actions/runs/47042002560 and https://github.com/jlevy/metabrowser/actions/runs/47042002330 . These planned lanes passed lint/distribution/demo, four Python 3.13 unit shards, three golden/serial shards, two admitted-Git shards, and ci-ok; Chrome and stack-integration were skipped by this plan. Parent native qualification https://github.com/jlevy/metabrowser/actions/runs/47042002551 passed 877 Swift tests (796+61+19+1), app/image builds, ad-hoc rehearsal and downloader checks. Its development app artifact 15689516111 matches service SHA-256 c33b0e973a56bbaaa70a46249806d57fab2f79959c77dfd68e4d9e5c64844c12 and is stamped source f3c7fd021f11898d00dfff414077d0fa2b5d40ec, build 6906, minimum 0.15.0. Child native https://github.com/jlevy/metabrowser/actions/runs/47042003875 passed tests and is building images at handoff; coordinator owns its remaining result and the separate published-0.16.0 qualification layer.

Local lightweight checks passed: 98 Doctor/app-contract/macOS-pin tests, Swift parse, static app-contract check, pinned Flowmark and diff checks. Published CLI 0.16.0 accepts all app commands and actually supplies plugins[].static_root for all 18 built-ins; no new required Doctor JSON fields were added. No local heavy build/full verify while external scratch was unavailable. Existing layer and combined guide pins/references validated before coordinator's third-layer edit; #1000 final guide validates 6 steps and 15 references. No merge, signing credentials, deployment, installed app or CLI changes.
