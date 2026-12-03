---
type: is
id: is-01m8t3q4sjxgm0jwb31pcc49gn
title: Gate native Doctor on the runtime eligibility used for server launches
kind: bug
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-02T00:53:29.356Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
review: null
created_at: 2026-12-02T00:50:49.259Z
updated_at: 2026-12-03T00:18:54.713Z
started_at: 2026-12-02T00:53:08.701Z
closed_at: 2026-12-03T00:18:54.712Z
close_reason: null
resolution: null
duplicate_of: null
---
Found during exact PR #1000 review. Check Setup uses selection.setup even when the saved executable is held for fingerprint revalidation or fails current trust checks. Apply the existing launch eligibility and add a regression for withheld runtime; keep user-chosen runtime semantics.

## Notes

Fixed in the local #1000 branch. Doctor applies fingerprint and executable trust eligibility before launching and before accepting results. Runtime withholding now synchronously clears and cancels the report even when a pending runtime choice owns validation. Astra cleared the repair. The exact focused run passed 42 Swift tests and the app contract. Full gate queued after the stack and typography runs.

Published and independently cleared at b254b186fbefe50199b834ea6caeca0c4ae6f271 on PR #1000; repair commit fb977c304362ca428c9e7661a4261bc8ded791f6. Exact CI https://github.com/jlevy/metabrowser/actions/runs/46999845181 and macOS qualification https://github.com/jlevy/metabrowser/actions/runs/46999845225 passed, including native live tests and ad hoc release rehearsal. Review C disposition: https://github.com/jlevy/metabrowser/pull/1000#issuecomment-7363024739. Local native gate passed 877 Swift tests, script checks and 40 Node tests; focused Python 111 passed and CLI goldens 17 commands passed. The full local verify did not pass: parity worker timeout (mb-8kpf) and one catalog-event assertion after 11455 passes; both passed an isolated serial recheck, and later local tiers were not run. Extra local LiveMetab passed 11/12 with the expected scratch-path trust refusal; the hosted trusted checkout passed all live checks. PR remains draft and unmerged; no runtime floor bump or deployment.
