---
type: is
id: is-01m8mfe0g05hdbe77n1n3jygv0
title: Parity self-test exceeds suite timeout while replaying all real sessions
kind: bug
status: in_progress
priority: 2
version: 2
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m2gb3gpn7vcsw0as4xa243tg
hold: null
hold_until: null
created_at: 2026-11-29T20:20:06.272Z
updated_at: 2026-11-30T07:29:42.096Z
started_at: 2026-11-30T07:29:42.095Z
---
During make verify PYTEST_WORKERS=4 on 2026-11-29, tests/test_check_parity.py::test_the_real_table_passes exceeded the suite timeout. The 55 s faulthandler dump was inside subprocess.run from devtools/check_parity.py::_interaction_session_contract (line 520); xdist worker gw0 then exited and was replaced. The standalone check_parity command immediately before the test tier passed. Reproduce on main under shared host load, measure the full real-table replay cost, and keep the checker executable and its negative tests effective without silently weakening the gate. Discovered while validating mb-wdoq; its production diff only changes overview CSS, and its focused Chrome checks passed.
