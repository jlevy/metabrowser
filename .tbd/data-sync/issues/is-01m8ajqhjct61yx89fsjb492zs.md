---
type: is
id: is-01m8ajqhjct61yx89fsjb492zs
title: Pin the upstream Lean 4 grammar as a fixture and test the port against it
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/done/plan-2026-11-25-lean-language-support.md
labels: []
dependencies: []
parent_id: is-01m8ahev7t0174z3a2vhhnpw81
created_at: 2026-11-26T00:05:20.076Z
updated_at: 2026-12-03T08:07:51.283Z
closed_at: 2026-11-26T00:20:01.922Z
close_reason: tests/fixtures/vscode-lean4 pinned at 9ac77ca5; tests/test_lean_grammar.py holds the port to it both ways
resolution: null
duplicate_of: null
---
Copy lean4.json at a recorded vscode-lean4 commit, with its Apache-2.0 LICENSE, under tests/fixtures/vscode-lean4/. A test asserts every upstream rule regex appears verbatim in the port's table, so refreshing the fixture fails until the port follows it.
