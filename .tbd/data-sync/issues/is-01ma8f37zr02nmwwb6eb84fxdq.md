---
type: is
id: is-01ma8f37zr02nmwwb6eb84fxdq
title: "PR #1132 B3: Defensive panel-handoff polish in subscribeActivePullsPanel"
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-416ede41@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8f2x0y6t746gn5jwdg4m59
hold: null
hold_until: null
review: null
created_at: 2026-12-20T00:54:43.959Z
updated_at: 2026-12-20T01:02:15.739Z
started_at: 2026-12-20T00:54:58.452Z
closed_at: 2026-12-20T01:02:15.739Z
close_reason: "Fixed in 20d374d75: added direct activeSession1 -> activeSession2 rebind branch in subscribeActivePullsPanel and passed { fromAddress: true } when window.location already matches chosenFilter on standalone-to-panel handoff. Confirmed by test_panel_handoff_no_duplicate_history_and_direct_session_replacement."
resolution: null
duplicate_of: null
---
Severity: Low (Suggestion). PR #1132 Review B (https://github.com/jlevy/metabrowser/pull/1132#pullrequestreview-6427338145). Where: src/metabrowser/builtin_plugins/github/pulls-page.js:1207-1236. Handle direct activeSession1 -> activeSession2 replacement cleanly and avoid pushing a duplicate browser history entry on standalone-to-panel filter handoff.
