---
type: is
id: is-01m8t3q4sjxgm0jwb31pcc49gn
title: Gate native Doctor on the runtime eligibility used for server launches
kind: bug
status: in_progress
priority: 1
version: 4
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
created_at: 2026-12-02T00:50:49.259Z
updated_at: 2026-12-02T01:03:43.778Z
started_at: 2026-12-02T00:53:08.701Z
---
Found during exact PR #1000 review. Check Setup uses selection.setup even when the saved executable is held for fingerprint revalidation or fails current trust checks. Apply the existing launch eligibility and add a regression for withheld runtime; keep user-chosen runtime semantics.

## Notes

Fixed in the local #1000 branch. Doctor applies fingerprint and executable trust eligibility before launching and before accepting results. Runtime withholding now synchronously clears and cancels the report even when a pending runtime choice owns validation. Astra cleared the repair. The exact focused run passed 42 Swift tests and the app contract. Full gate queued after the stack and typography runs.
