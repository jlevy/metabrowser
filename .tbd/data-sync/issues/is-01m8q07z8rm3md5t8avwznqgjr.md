---
type: is
id: is-01m8q07z8rm3md5t8avwznqgjr
title: Make the inventory file budget an explicit CLI setting
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-30-global-cli-settings.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m0k5wh7jgr0dgs5y78kwwke1
hold: null
hold_until: null
created_at: 2026-11-30T19:52:23.062Z
updated_at: 2026-11-30T19:59:35.111Z
started_at: 2026-11-30T19:53:01.106Z
---
Implement one declarative metab --settings mode and the first operator setting inventory_max_files. List effective value/source without writes. Store only explicit non-default overrides in private operator config, preserve other preferences, and reset exactly one key. Apply the effective capacity to inventory consumers and explain the default, coverage, and memory/time tradeoff in the README.
