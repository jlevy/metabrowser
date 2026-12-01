---
type: is
id: is-01m8sxjf6yrfrn30rznt368j99
title: "PR #1003 A6: The golden allow-list is per golden, which masks regressions, and the live stream has no golden"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:24.638Z
updated_at: 2026-12-01T23:15:18.820Z
started_at: 2026-12-01T23:03:35.621Z
closed_at: 2026-12-01T23:15:18.820Z
close_reason: "A6: fixed in `b506e5f46`: `tests/provider_differences.py` keys each entry by golden and command, with one of three kinds: unsupported, which must print the named typed answer; known; or accepted. The fdu job requires every unlisted command to pass and every listed one to answer as its entry says. `/api/events` and `/_debug/inventory` keep their Parity Registry exemptions for the reasons it states (a stream with no envelope; wall and CPU times). Their fdu evidence is named: the conformance change cases, plus `tests/test_browser_events_route.py` and `tests/test_inventory_debug_route.py` run in the fdu job."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A6, severity Medium. plan:155, :355-357, :391-395; arch-parity-registry.md:119, :123. Fix: key differences per command; state /api/events and /_debug/inventory exemptions and their fdu evidence.
