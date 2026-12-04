---
type: is
id: is-01m904cbh5jxykygehqz27x3mh
title: Allow short bounded pages in provider conformance tests
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m9045f59q255ja6c5kbr5r9c
hold: null
hold_until: null
created_at: 2026-12-04T08:57:50.884Z
updated_at: 2026-12-04T08:58:10.761Z
started_at: 2026-12-04T08:58:10.760Z
---
Exact-head review of #1009 found that a provider returning a legal one-row directory, filtered-tree or catalog page can be falsely required to refuse. Exercise real bounds and complete page assembly, and keep exact Python refusals in Python-only tests.
