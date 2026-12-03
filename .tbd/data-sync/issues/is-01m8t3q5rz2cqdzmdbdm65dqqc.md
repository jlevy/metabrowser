---
type: is
id: is-01m8t3q5rz2cqdzmdbdm65dqqc
title: Make copied native Doctor rerun commands safe for unusual executable paths
kind: bug
status: closed
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-02T00:53:29.755Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
review: null
created_at: 2026-12-02T00:50:50.266Z
updated_at: 2026-12-03T00:18:54.723Z
started_at: 2026-12-02T00:53:09.162Z
closed_at: 2026-12-03T00:18:54.723Z
close_reason: null
resolution: null
duplicate_of: null
---
Found during exact PR #1000 review. Copy Command and report context use LaunchSpec.commandLine for paths that can contain line breaks or control/format characters. Use the CLI Doctor hint’s copy-safety semantics so unsupported paths cannot produce a misleading shell-ready command. Preserve shell quoting and actual process launch.

## Notes

Fixed in the local #1000 branch. Copy Command withholds exact shell commands containing invisible path characters and preserves quoting for visible paths. Copied report context displays controls safely. Astra cleared the repair and the exact 42-test Swift run passed. Full gate queued.

Published and independently cleared at b254b186fbefe50199b834ea6caeca0c4ae6f271 on PR #1000; repair commit fb977c304362ca428c9e7661a4261bc8ded791f6. Exact CI https://github.com/jlevy/metabrowser/actions/runs/46999845181 and macOS qualification https://github.com/jlevy/metabrowser/actions/runs/46999845225 passed, including native live tests and ad hoc release rehearsal. Review C disposition: https://github.com/jlevy/metabrowser/pull/1000#issuecomment-7363024739. Local native gate passed 877 Swift tests, script checks and 40 Node tests; focused Python 111 passed and CLI goldens 17 commands passed. The full local verify did not pass: parity worker timeout (mb-8kpf) and one catalog-event assertion after 11455 passes; both passed an isolated serial recheck, and later local tiers were not run. Extra local LiveMetab passed 11/12 with the expected scratch-path trust refusal; the hosted trusted checkout passed all live checks. PR remains draft and unmerged; no runtime floor bump or deployment.
