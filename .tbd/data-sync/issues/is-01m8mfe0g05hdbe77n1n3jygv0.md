---
type: is
id: is-01m8mfe0g05hdbe77n1n3jygv0
title: Parity self-test exceeds suite timeout while replaying all real sessions
kind: bug
status: in_progress
priority: 2
version: 7
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46373907127
    at: 2026-11-30T07:30:07.412Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-11-29T20:20:06.272Z
updated_at: 2026-12-02T01:02:25.023Z
started_at: 2026-11-30T07:29:42.095Z
---
During make verify PYTEST_WORKERS=4 on 2026-11-29, tests/test_check_parity.py::test_the_real_table_passes exceeded the suite timeout. The 55 s faulthandler dump was inside subprocess.run from devtools/check_parity.py::_interaction_session_contract (line 520); xdist worker gw0 then exited and was replaced. The standalone check_parity command immediately before the test tier passed. Reproduce on main under shared host load, measure the full real-table replay cost, and keep the checker executable and its negative tests effective without silently weakening the gate. Discovered while validating mb-wdoq; its production diff only changes overview CSS, and its focused Chrome checks passed.

## Notes

The same parity replay timed out on the loaded Mac in both reviewed head runs for PRs #977 and #978. The make lint-check parity command passed on both earlier in the same runs. Both exact PR standard CI runs passed. Independent full make verify against both exact PR heads is running in GitHub Actions run 46373907127, while the existing test remains unchanged.

November 30 Setup b7b006512 and settings 9e0f33428 both stopped making progress after their workers timed out at 180 s in the unchanged real parity self-test. Both were at 99% before the controllers were interrupted, with surviving workers waiting on their queues. The Setup retry uses the installed Node 24.19.0 toolchain, two workers, and a 480 s outer test allowance with no worker restart. Its standalone parity command passes; this retains all checks and records the full result in the external-drive verification log.

December 1 stack sidebar work reproduced the 55 s pre-timeout dump during check_parity replay inside pytest at both four and two workers. Standalone make lint-check parity and all four isolated failing tests passed. Stopped the second full run as soon as the known worker timeout made the gate fail. The next serial queue uses the previously documented 480 s local outer allowance with no worker restart, while preserving individual subprocess deadlines, all checks, and hosted CI settings.
