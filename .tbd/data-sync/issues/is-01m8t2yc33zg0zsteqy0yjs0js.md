---
type: is
id: is-01m8t2yc33zg0zsteqy0yjs0js
title: "PR #1006 A1: metab --show of a folder misreports both inventory outcomes"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t2ybeg2s4q1rhbq61nap63
hold: null
hold_until: null
created_at: 2026-12-02T00:37:17.539Z
updated_at: 2026-12-02T01:10:04.995Z
started_at: 2026-12-02T00:37:22.934Z
closed_at: 2026-12-02T01:10:04.995Z
close_reason: "A1 fixed in 9b5c16f8: --show names a typed 503's code and sentence; golden block --show docs"
resolution: null
duplicate_of: null
---
src/metabrowser/cli/show_cli.py:651-653 prints 'is not a selection the browser can open (HTTP 503)'. Fix: a 503 whose JSON carries code raises CLIError(display_path: code: error); add --show docs to the golden; name it in changelog.d/mb-afth.md. Severity: Low. PR #1006, review A: https://github.com/jlevy/metabrowser/pull/1006#issuecomment-7330731870
